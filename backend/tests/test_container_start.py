"""Isolated startup regressions. No host permission changes or external calls."""
import os
import sqlite3

import pytest

from backend.app import container_start as launch
from backend.app.api import production
from backend.app.integrations.github.storage import Store


def test_storage_startup_preserves_data(tmp_path):
    store = Store(tmp_path / "state.sqlite")
    production.check_storage(store)
    with store.transaction() as db:
        db.execute("INSERT INTO cache VALUES ('probe', 1, 'ok')")
    production.check_storage(store)
    with store.transaction() as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("SELECT data FROM cache WHERE id='probe'").fetchone() == ("ok",)


def test_foreign_database_fails_closed(tmp_path):
    path = tmp_path / "foreign.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE unrelated (value)")
    db.close()
    before = path.read_bytes()
    with pytest.raises(SystemExit, match="SQLite storage unavailable"):
        production.check_storage(Store(path))
    assert path.read_bytes() == before


@pytest.mark.parametrize("suffix", ["", "-journal", "-wal", "-shm"])
def test_link_rejected_before_open(tmp_path, suffix, monkeypatch):
    path = tmp_path / "state.sqlite"
    monkeypatch.setattr(type(path), "is_symlink", lambda p: str(p) == str(path) + suffix)
    with pytest.raises(SystemExit, match="SQLite storage unavailable"):
        production.check_storage(Store(path))
    assert not path.exists()


def test_root_never_starts_server(monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0, raising=False)
    with pytest.raises(SystemExit, match="Refusing"):
        production.main()


def test_container_identity(monkeypatch):
    monkeypatch.setattr(os, "umask", lambda mask: None)
    monkeypatch.setattr(os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(os, "getegid", lambda: 10001, raising=False)
    calls = []
    monkeypatch.setattr(launch, "prepare_volume", lambda: calls.append("prepare"))
    monkeypatch.setattr(os, "execv", lambda path, args: calls.append(args))
    monkeypatch.setenv("BOUNTYSENSE_DB", "/tmp/other")
    with pytest.raises(PermissionError):
        launch.main()
    assert not calls
    monkeypatch.setenv("BOUNTYSENSE_DB", launch.PERSISTENT_DB)
    launch.main()
    assert calls[0] == "prepare"
    assert calls[1][:5] == ["/usr/bin/setpriv", "--no-new-privs", "--clear-groups",
                            "--regid=10001", "--reuid=10001"]
    monkeypatch.setattr(os, "geteuid", lambda: 10001)
    launch.main()
    assert calls[2] == "prepare"
    assert calls[3] == ["/usr/bin/setpriv", "--no-new-privs", *calls[1][5:]]
    monkeypatch.setenv("BOUNTYSENSE_DB", "/data/public.sqlite3")
    launch.main()
    assert calls[4] == calls[1][5:]
    assert calls[4][-1] == "backend.app.api.production"


@pytest.mark.parametrize("uid", [0, 10001])
def test_missing_persistent_mount(uid, monkeypatch):
    monkeypatch.setenv("BOUNTYSENSE_DB", launch.PERSISTENT_DB)
    monkeypatch.setattr(os, "umask", lambda mask: None)
    monkeypatch.setattr(os, "geteuid", lambda: uid, raising=False)
    monkeypatch.setattr(os, "getegid", lambda: 10001, raising=False)
    def missing():
        raise PermissionError

    monkeypatch.setattr(launch, "prepare_volume", missing)
    monkeypatch.setattr(os, "execv", lambda *_: pytest.fail("executed without mount"))
    with pytest.raises(PermissionError):
        launch.main()


def test_legacy_unchanged_without_authorization(tmp_path):
    path = tmp_path / "legacy.sqlite"
    store = Store(path)
    with store.transaction() as db:
        db.execute("INSERT INTO cache VALUES ('probe', 1, 'keep')")
        db.execute("INSERT INTO quota VALUES ('core', '{}')")
        db.execute("PRAGMA user_version=1")
    original = path.read_bytes()
    with pytest.raises(SystemExit, match="SQLite storage unavailable"):
        production.check_storage(store)
    assert path.read_bytes() == original
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
        assert db.execute("SELECT data FROM cache").fetchone() == ("keep",)
    db.close()
    from backend.app.integrations.github.storage import migrate_v1
    with pytest.raises(sqlite3.DatabaseError):
        Store(path, adopt=True).load(60)
    assert path.read_bytes() == original
    migrate_v1(path)
    production.check_storage(store)
    with store.transaction() as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        assert db.execute("SELECT count(*) FROM cache").fetchone() == (0,)
        assert db.execute("SELECT resource FROM quota").fetchone() == ("core",)
    with pytest.raises(sqlite3.DatabaseError):
        migrate_v1(path)


@pytest.mark.parametrize("suffix", ["", "-wal", "-journal", "-shm"])
def test_not_fresh(tmp_path, suffix):
    path = tmp_path / "state.sqlite"
    marker = tmp_path / (path.name + suffix)
    marker.touch()
    with pytest.raises(SystemExit):
        production.check_storage(Store(path))
    assert marker.read_bytes() == b""
    assert path.exists() == (not suffix)


@pytest.mark.parametrize("alias", ["/data//bountysense/public.sqlite3",
                                   "/data/tmp/../bountysense/public.sqlite3"])
def test_noncanonical_volume_path(alias):
    with pytest.raises(PermissionError):
        launch.persistent_path(alias)
