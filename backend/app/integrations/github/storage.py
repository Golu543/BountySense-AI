"""Local SQLite state, with fenced writes and indexed cache lookups."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import time
from uuid import uuid4


class Busy(Exception):
    pass


def digest(value):
    return sha256(json.dumps(value, default=str, sort_keys=True).encode()).hexdigest()


APP_ID = 0x42534E53
LEASE_SECONDS = 55
LEGACY = {
    "cache": "id TEXT PRIMARY KEY, at REAL, data TEXT",
    "history": "issue INTEGER, at REAL, status TEXT, complete INTEGER",
    "quota": "resource TEXT PRIMARY KEY, data TEXT",
    "lease": "id INTEGER PRIMARY KEY, owner TEXT, until REAL",
}
TABLES = {**LEGACY, "revisions": "issue INTEGER PRIMARY KEY, stamp REAL, fingerprint TEXT, timeline TEXT"}


def schema(tables):
    return {name: f"CREATE TABLE {name} ({columns})" for name, columns in tables.items()}


def layout(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    identity = db.execute("PRAGMA application_id").fetchone()[0]
    objects = dict(db.execute("SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL"))
    return identity, version, objects


def validate_existing(store):
    """Inspect an existing file before opening the production writer."""
    uri = store.path.absolute().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        current = layout(db)
    if current == (APP_ID, 2, schema(TABLES)):
        return
    if store.adopt and current == (0, 2, schema(LEGACY)):
        return
    raise sqlite3.DatabaseError("Unrecognized or migration-required database")


def migrate_v1(path):
    """Offline only, on an explicitly selected, backed-up version 1 database."""
    uri = Path(path).absolute().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db, db:
        db.execute("BEGIN EXCLUSIVE")
        if layout(db) != (APP_ID, 1, schema(TABLES)):
            raise sqlite3.DatabaseError("Expected a recognized BountySense v1 database")
        db.execute("DELETE FROM cache")
        db.execute("PRAGMA user_version=2")


def initialize(db, adopt):
    identity, version, objects = layout(db)
    if (identity, version, objects) == (0, 0, {}):
        for ddl in schema(TABLES).values():
            db.execute(ddl)
    elif adopt and identity == 0 and version == 2 and objects == schema(LEGACY):
        # Explicit adoption only. Preserve the legacy tables and quota state.
        db.execute(schema(TABLES)["revisions"])
    elif identity == APP_ID and version == 2 and objects == schema(TABLES):
        return
    else:
        raise sqlite3.DatabaseError("Unrecognized BountySense database or schema")
    db.execute(f"PRAGMA application_id={APP_ID}")
    db.execute("PRAGMA user_version=2")


class Store:
    def __init__(self, path, *, adopt=False):
        self.path = Path(path)
        self.adopt = adopt
        self.owner = ContextVar("scan_owner", default=None)

    @contextmanager
    def transaction(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=1)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                initialize(db, self.adopt)
                owner = self.owner.get()
                if owner:
                    now = time.time()
                    renewed = db.execute("UPDATE lease SET until=? WHERE id=1 AND owner=? AND until>?",
                                         (now + LEASE_SECONDS, owner, now))
                    if not renewed.rowcount:
                        raise Busy
                yield db
        finally:
            db.close()

    @contextmanager
    def scan(self):
        owner = uuid4().hex
        with self.transaction() as db:
            now = time.time()
            db.execute("DELETE FROM lease WHERE until<=?", (now,))
            if not db.execute("INSERT OR IGNORE INTO lease VALUES(1,?,?)",
                              (owner, now + LEASE_SECONDS)).rowcount:
                raise Busy
            db.execute("DELETE FROM history WHERE at<?", (now - 7 * 86400,))
        token = self.owner.set(owner)
        try:
            yield
        finally:
            self.owner.reset(token)
            with self.transaction() as db:
                db.execute("DELETE FROM lease WHERE id=1 AND owner=?", (owner,))

    def revisions(self, incoming):
        """Equal-time disagreements remain quarantined until a newer observation."""
        with self.transaction() as db:
            count = db.execute("SELECT count(*) FROM revisions").fetchone()[0]
            for issue, (stamp, fingerprint) in incoming.items():
                old = db.execute("SELECT stamp FROM revisions WHERE issue=?", (issue,)).fetchone()
                if not old:
                    if count >= 100_000:
                        raise sqlite3.DatabaseError("Revision capacity reached")
                    count += 1
                db.execute("""
                    INSERT INTO revisions VALUES(?,?,?,NULL)
                    ON CONFLICT(issue) DO UPDATE SET
                    timeline=CASE WHEN excluded.stamp>revisions.stamp THEN NULL ELSE timeline END,
                    stamp=excluded.stamp,
                    fingerprint=CASE WHEN excluded.stamp=revisions.stamp
                        AND excluded.fingerprint!=revisions.fingerprint THEN ''
                        ELSE excluded.fingerprint END
                    WHERE excluded.stamp>=revisions.stamp
                """, (issue, stamp, fingerprint))
            return {issue: db.execute("SELECT stamp,fingerprint FROM revisions WHERE issue=?",
                                      (issue,)).fetchone() for issue in incoming}

    def confirm_timeline(self, issue, fingerprint):
        """Do not let an older or contradictory timeline replace known evidence."""
        with self.transaction() as db:
            previous = db.execute("SELECT timeline FROM revisions WHERE issue=?", (issue,)).fetchone()
            if previous is None:
                return False
            # Empty string is a persistent quarantine. Only revisions() can
            # clear it, and only for a strictly newer issue revision.
            accepted = bool(fingerprint) and previous[0] in (None, fingerprint, fingerprint.partition(":")[0])
            db.execute("UPDATE revisions SET timeline=? WHERE issue=?",
                       (fingerprint if accepted else "", issue))
            return accepted

    def get(self, key, ttl):
        now = time.time()
        with self.transaction() as db:
            entry = db.execute("SELECT at,data FROM cache WHERE id=? AND at>? AND at<=?",
                               (key, now - ttl, now)).fetchone()
        if entry:
            try:
                return entry[0], json.loads(entry[1])
            except (ValueError, RecursionError):
                self.discard([key])
        return None

    def load(self, ttl):
        """Offline inspection only. Scans use get()."""
        now = time.time()
        with self.transaction() as db:
            rows = db.execute("SELECT id,at,data FROM cache WHERE at>? AND at<=?",
                              (now - ttl, now)).fetchall()
        return {key: (at, json.loads(raw)) for key, at, raw in rows}

    def put(self, key, at, data, issue=None):
        encoded = json.dumps(data, separators=(",", ":"), ensure_ascii=True)
        with self.transaction() as db:
            if len(encoded) <= 4_000_000:
                db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?)", (key, at, encoded))
                db.execute("DELETE FROM cache WHERE rowid IN (SELECT rowid FROM cache "
                           "ORDER BY at DESC,rowid DESC LIMIT -1 OFFSET 160)")
                while db.execute("SELECT sum(length(data)) FROM cache").fetchone()[0] > 32_000_000:
                    db.execute("DELETE FROM cache WHERE rowid=(SELECT rowid FROM cache ORDER BY at LIMIT 1)")
            else:
                db.execute("DELETE FROM cache WHERE id=?", (key,))
            if issue is not None:
                row = data[0]
                db.execute("INSERT INTO history VALUES(?,?,?,?)",
                           (issue, time.time(), row["status"], int(row["timeline_complete"])))
                db.execute("DELETE FROM history WHERE rowid IN (SELECT rowid FROM history "
                           "ORDER BY rowid DESC LIMIT -1 OFFSET 1000)")

    def discard(self, keys):
        if keys:
            with self.transaction() as db:
                db.executemany("DELETE FROM cache WHERE id=?", [(k,) for k in keys])


def local_store():
    return Store(os.getenv("BOUNTYSENSE_DB") or
                 Path(__file__).resolve().parents[4] / ".bountysense" / "public.sqlite3",
                 adopt=os.getenv("BOUNTYSENSE_ADOPT_V2") == "1")
