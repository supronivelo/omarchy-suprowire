"""Keep only opaque fingerprints of successful sender pairings on this device."""

import hashlib
import os
import stat
import tempfile
from pathlib import Path


def fingerprint(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def location(namespace):
    base = os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "omarchy-suprowire" / fingerprint(namespace)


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


def remember(namespace, reference):
    """Always leave the send receipt intact, even on a read-only system."""
    path = location(namespace)
    tmp = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not private(path.parent):
            return
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(fingerprint(reference).encode("ascii"))
        tmp.replace(path)
    except OSError:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
