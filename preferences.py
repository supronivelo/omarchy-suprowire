"""Private preferences for the directory and successful sender pairings."""

import fcntl
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

NAMESPACE = re.compile(r"[a-z][a-z0-9_-]{0,31}")
PREFIXES = ("", "local/", "other/", "team/", "automatic/")
MAX_FOLDS = 512 * len(PREFIXES)
MAX_BYTES = 256 * 1024


def fingerprint(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def state_dir():
    base = Path(os.getenv("XDG_STATE_HOME", ""))
    if not base.is_absolute():
        base = Path.home() / ".local/state"
    return base / "omarchy-suprowire"


def location(namespace):
    return state_dir() / fingerprint(namespace)


def private(folder):
    info = folder.lstat()
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077


def matches(namespace, reference):
    path = location(namespace)
    try:
        if not private(path.parent) or not stat.S_ISREG(path.lstat().st_mode):
            return False
        with path.open("rb") as f:
            return f.read(65) == fingerprint(reference).encode("ascii")
    except OSError:
        return False


def write_private(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not private(path.parent):
        raise PermissionError
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
        tmp.replace(path)
    except OSError:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        raise


def remember(namespace, reference):
    """Always leave the send receipt intact, even on a read-only system."""
    try:
        write_private(location(namespace), fingerprint(reference).encode("ascii"))
    except OSError:
        pass


def read_json(stream):
    data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError
    return json.loads(data)


def read_folds(path):
    try:
        if not private(path.parent):
            raise PermissionError
        info = path.lstat()
    except FileNotFoundError:
        return {}
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or info.st_nlink != 1):
        raise PermissionError
    with path.open("rb") as stream:
        data = read_json(stream)
    if not isinstance(data, dict) or len(data) > MAX_FOLDS or any(
        not re.fullmatch("[0-9a-f]{64}", key) or type(value) is not bool
        for key, value in data.items()
    ):
        raise ValueError
    return data


def load_folds(namespaces):
    """Resolve opaque preferences only for namespaces in the current directory."""
    try:
        saved = read_folds(state_dir() / "folds.json")
    except (OSError, ValueError, RecursionError):
        return {}
    if not saved:
        return {}
    folded = {}
    for ns in namespaces:
        if not isinstance(ns, str) or not NAMESPACE.fullmatch(ns):
            continue
        for prefix in PREFIXES:
            key = prefix + ns
            digest = fingerprint(key)
            if digest in saved:
                folded[key] = saved[digest]
        if len(folded) == len(saved):
            break
    return folded


def save_folds(changes):
    """Merge explicit choices without forgetting groups missing from this directory."""
    if not isinstance(changes, dict) or len(changes) > MAX_FOLDS:
        raise ValueError
    for key, value in changes.items():
        prefix, slash, ns = key.rpartition("/")
        if prefix + slash not in PREFIXES or not NAMESPACE.fullmatch(ns) or type(value) is not bool:
            raise ValueError
    path = state_dir() / "folds.json"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Independent bars can update different namespaces at the same time.
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        saved = read_folds(path)
        for key, value in changes.items():
            digest = fingerprint(key)
            saved.pop(digest, None)
            saved[digest] = value
        recent = dict(list(saved.items())[-MAX_FOLDS:])
        write_private(path, json.dumps(recent, separators=(",", ":")).encode("ascii"))
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        if sys.argv[1:] != ["save"]:
            raise ValueError
        save_folds(read_json(sys.stdin.buffer))
        print('{"ok":true}')
    except (OSError, ValueError, RecursionError):
        print('{"ok":false}')
