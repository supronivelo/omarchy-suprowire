"""One user-requested Wayland capture. No clipboard monitor or background reader."""

import json
import os
from pathlib import Path
import re
import secrets
import select
import stat
import subprocess
import sys
import time

MAX_TEXT = 16_000
MAX_PNG = 4 * 1024 * 1024
TOKEN = re.compile(r"[0-9a-f]{32}")
PNG = b"\x89PNG\r\n\x1a\n"


class CaptureError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def output(command, limit, timeout, failure):
    """Bound even a misbehaving clipboard provider without buffering its output."""
    deadline = time.monotonic() + timeout
    try:
        proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        raise CaptureError("missing_tool") from None
    data = bytearray()
    with proc:
        try:
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([proc.stdout], [], [], left)[0]:
                    raise CaptureError("timeout")
                chunk = os.read(proc.stdout.fileno(), 65536)
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > limit:
                    raise CaptureError("too_large")
            if proc.wait(timeout=max(0, deadline - time.monotonic())):
                raise CaptureError(failure)
        except subprocess.TimeoutExpired:
            raise CaptureError("timeout") from None
        finally:
            if proc.poll() is None:
                proc.kill()
    return data


def clipboard(primary):
    command = ["wl-paste", "--no-newline", "--type", "text"]
    if primary:
        command.append("--primary")
    try:
        text = output(command, 4 * MAX_TEXT, 3, "no_text").decode("utf-8")
    except UnicodeDecodeError:
        raise CaptureError("no_text") from None
    if len(text) > MAX_TEXT:
        raise CaptureError("too_large")
    if not text.strip() or "\0" in text:
        raise CaptureError("no_text")
    return {"text": text}


def check_private(path, directory):
    info = path.lstat()
    right_kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not right_kind or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise CaptureError("invalid_capture")
    if not directory and info.st_nlink != 1:
        raise CaptureError("invalid_capture")
    return info


def root():
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", ""))
    if not runtime.is_absolute() or runtime.resolve() != runtime:
        raise CaptureError("invalid_capture")
    check_private(runtime, True)
    base = runtime / "suprowire-omarchy"
    base.mkdir(mode=0o700, exist_ok=True)
    check_private(base, True)
    return base


def capture_dir(token):
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise CaptureError("invalid_capture")
    path = root() / token
    check_private(path, True)
    return path


def screenshot_path(token):
    """Only permit a private capture by opaque token, never a path from QML."""
    try:
        path = capture_dir(token) / "region.png"
        info = check_private(path, False)
        if 24 <= info.st_size <= MAX_PNG:
            with path.open("rb") as stream:
                if stream.read(len(PNG)) == PNG:
                    return path
    except OSError:
        pass
    raise CaptureError("invalid_capture")


def discard(token):
    try:
        folder = capture_dir(token)
        (folder / "region.png").unlink(missing_ok=True)
        folder.rmdir()
    except FileNotFoundError:
        pass


def prune(base):
    # Recover abandoned captures after an interrupted desktop session.
    cutoff = time.time() - 3600
    for folder in base.iterdir():
        if TOKEN.fullmatch(folder.name):
            try:
                if folder.lstat().st_mtime < cutoff:
                    discard(folder.name)
            except (OSError, CaptureError):
                continue


def region():
    base = root()
    prune(base)
    selected = output(["slurp"], 128, 45, "cancelled").strip()
    match = re.fullmatch(rb"-?[0-9]{1,6},-?[0-9]{1,6} ([1-9][0-9]{0,4})x([1-9][0-9]{0,4})", selected)
    if not match:
        raise CaptureError("cancelled")
    if int(match[1]) * int(match[2]) > 16_000_000:
        raise CaptureError("too_large")
    data = output(["grim", "-s", "1", "-g", selected.decode("ascii"), "-t", "png", "-"],
                  MAX_PNG, 12, "capture_failed")
    if not data.startswith(PNG) or len(data) < 24:
        raise CaptureError("capture_failed")
    token = secrets.token_hex(16)
    folder = base / token
    folder.mkdir(mode=0o700)
    path = folder / "region.png"
    try:
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
            stream.write(data)
    except OSError:
        discard(token)
        raise
    return {"token": token, "path": str(path)}


def run(args):
    if args in (["selection"], ["clipboard"]):
        return clipboard(args[0] == "selection")
    if args == ["region"]:
        return region()
    if len(args) == 2 and args[0] == "discard":
        discard(args[1])
        return {}
    raise CaptureError("invalid_request")


if __name__ == "__main__":
    try:
        result = {"ok": True, **run(sys.argv[1:])}
    except CaptureError as exc:
        result = {"ok": False, "error": exc.code}
    except OSError:
        result = {"ok": False, "error": "capture_failed"}
    print(json.dumps(result, separators=(",", ":")))
