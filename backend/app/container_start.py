"""Linux container launcher. Run isolated (-I -S) before importing application code."""
import os
import posixpath
import stat
import sys

UID = GID = 10001
MOUNT = "/data"
CHILD = "bountysense"
PERSISTENT_DB = f"{MOUNT}/{CHILD}/public.sqlite3"


def prepare_volume():
    # No configurable privileged paths. Bind mounts can share a device number.
    with open("/proc/self/mountinfo", "rb") as mounts:
        if not any(line.split()[4] == b"/data" for line in mounts):
            raise PermissionError
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(MOUNT, flags)
    try:
        root = os.fstat(parent)
        if root.st_uid != 0 or root.st_mode & 0o022 or not root.st_mode & 0o001:
            raise PermissionError
        # Refuse to silently start a second database over a local Compose layout.
        if "public.sqlite3" in os.listdir(parent):
            raise PermissionError
        if os.geteuid() == 0:
            try:
                os.mkdir(CHILD, 0o700, dir_fd=parent)
            except FileExistsError:
                pass  # Never adopt, chmod or chown an existing directory.
            else:
                child = os.open(CHILD, flags, dir_fd=parent)
                try:
                    os.fchown(child, UID, GID)
                finally:
                    os.close(child)
        info = os.stat(CHILD, dir_fd=parent, follow_symlinks=False)
        if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700
                or (info.st_uid, info.st_gid) != (UID, GID)):
            raise PermissionError
    finally:
        os.close(parent)


def persistent_path(path):
    # Reject spelling variants rather than letting them bypass the mount gate.
    if posixpath.abspath(os.fspath(path)).lstrip("/") == PERSISTENT_DB.lstrip("/"):
        if os.fspath(path) != PERSISTENT_DB:
            raise PermissionError
        return True
    return False


def main():
    os.umask(0o077)
    command = [sys.executable, "-m", "backend.app.api.production"]
    root = os.geteuid() == 0
    persistent = persistent_path(os.getenv("BOUNTYSENSE_DB", ""))
    if root and not persistent:
        raise PermissionError
    if not root and (os.geteuid(), os.getegid()) != (UID, GID):
        raise PermissionError
    if persistent:
        prepare_volume()
    if root:
        command = ["/usr/bin/setpriv", "--no-new-privs", "--clear-groups",
                   f"--regid={GID}", f"--reuid={UID}", *command]
    elif persistent:
        command = ["/usr/bin/setpriv", "--no-new-privs", *command]
    os.execv(command[0], command)


if __name__ == "__main__":
    try:
        main()
    except OSError:
        sys.exit("Container storage or runtime identity unavailable")
