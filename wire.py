"""Small JSON bridge to the installed SuproWire client. No chat credentials in QML."""

import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path
from uuid import UUID

MAX_JSON = 1024 * 1024
MAX_ROWS = 512
NAME = r"[a-z][a-z0-9_-]{0,31}"
ADDRESS = re.compile(rf"{NAME}/(?:(?!default/){NAME}/)?{NAME}")
STATES = {
    "online", "offline", "registered", "reconnecting", "connecting", "waiting",
    "off", "paused", "disabled", "uncertain", "replies_only", "unknown",
    "missing_codex", "codex_unavailable",
}
ROUTES = {
    "queue_ready", "desktop_ready", "monitor_unverified", "desktop_waiting",
    "desktop_blocked", "unverified",
}


class WireError(Exception):
    """Only these static error codes may cross the bridge."""


def require(condition, code="failed"):
    if not condition:
        raise WireError(code)


def expired(*_):
    raise WireError("timeout")


def binary():
    exe = shutil.which("suprowire") or shutil.which(str(Path.home() / ".local/bin/suprowire"))
    require(exe, "missing")
    return exe


def client(*args, body=b"", timeout=12):
    """Keep private text off argv. Bound both the pipe and the process lifetime."""
    with subprocess.Popen(
        [binary(), *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        signal.alarm(timeout)
        try:
            proc.stdin.write(body)
            proc.stdin.close()
            data = proc.stdout.read(MAX_JSON + 1)
            require(len(data) <= MAX_JSON)
            require(proc.wait() == 0)
        finally:
            signal.alarm(0)
            if proc.poll() is None:
                proc.kill()
    result = json.loads(data)
    require(isinstance(result, dict))
    return result


def address(value):
    return isinstance(value, str) and ADDRESS.fullmatch(value) is not None


def namespace(agent):
    return agent.split("/")[1] if agent.count("/") == 2 else "default"


def uuid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def database():
    base = os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state"
    state = Path(os.getenv("SUPROWIRE_STATE_DIR") or Path(base) / "suprowire")
    return state.absolute() / "bindings.db"


def bindings():
    """Only the CLI opens a profile. Obtain its path from the paired chat ledger."""
    path = database()
    directory, db = path.parent.lstat(), path.lstat()
    require(stat.S_ISDIR(directory.st_mode) and not directory.st_mode & 0o077)
    require(stat.S_ISREG(db.st_mode) and not db.st_mode & 0o022)
    require(directory.st_uid == db.st_uid == os.getuid())
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        require(conn.execute("PRAGMA user_version").fetchone()[0] == 6)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""
            SELECT agent, host, namespace, agent_id, namespace_id, profile, generation
            FROM bindings WHERE session IS NOT NULL AND state NOT IN ('off','disabled')
            AND generation NOT IN (SELECT generation FROM work_senders) LIMIT ?
        """, (MAX_ROWS + 1,)).fetchall()
    require(len(rows) <= MAX_ROWS)
    result = {}
    for row in rows:
        agent = row["agent"]
        if agent in result:
            # The address is ambiguous across servers. Never pick the first one.
            result[agent] = None
            continue
        result[agent] = binding(row)
    return result


def binding(row):
    agent, path = row["agent"], Path(row["profile"])
    if (not address(agent) or namespace(agent) != row["namespace"]
            or row["host"] not in ("codex", "claude") or not uuid(row["generation"])
            or not path.is_absolute()
            or not all(type(row[k]) is int and row[k] > 0 for k in ("agent_id", "namespace_id"))):
        return None
    try:
        info = path.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        return None
    # Invalidate the sender if the chat moved or its profile was replaced.
    stamp = [*row, info.st_dev, info.st_ino, info.st_ctime_ns]
    pin = hashlib.sha256(json.dumps(stamp).encode()).hexdigest()
    return dict(row, pin=pin)


def status():
    binary()
    if not database().exists():
        return dict(agents=[], unavailable=0)
    overview = client("status")
    rows = overview.get("bindings")
    unavailable = overview.get("unavailable_accounts", 0)
    require(type(unavailable) is int and 0 <= unavailable <= MAX_ROWS)
    require(isinstance(rows, list) and len(rows) <= MAX_ROWS)
    mains, agents, seen = bindings(), [], set()
    for row in rows:
        require(isinstance(row, dict))
        agent = row.get("agent")
        require(address(agent) and agent not in seen)
        seen.add(agent)
        host = row.get("client")
        if host not in ("codex", "claude"):
            host = "unknown"
        state, route = row.get("state"), row.get("route")
        state = state if state in STATES else "unknown"
        if state != "online" or route not in ROUTES:
            route = "unverified"
        project = row.get("project")
        local = isinstance(project, str) and "current" in row
        project = "".join(c for c in project[:80] if c.isprintable() and c not in "<>&") if local else ""
        main = mains.get(agent)
        eligible = bool(local and main and host == main["host"] and not row.get("replies_only")
                        and state not in {"disabled", "off", "replies_only"})
        agents.append(dict(agent=agent, client=host, state=state, route=route, project=project,
                           local=local, sender=eligible, pin=main["pin"] if eligible else ""))
    return dict(agents=agents, unavailable=unavailable)


def sender(reference):
    agent, sep, pin = reference.partition("@")
    require(address(agent), "sender")
    main = bindings().get(agent)
    require(main and (not sep or pin == main["pin"]), "sender")
    return main


def contacts(main):
    identity = client("--profile", main["profile"], "contacts")
    for field in ("agent", "namespace", "agent_id", "namespace_id"):
        require(type(identity.get(field)) is type(main[field]) and identity[field] == main[field], "sender")
    rows = identity.get("contacts")
    require(isinstance(rows, list) and len(rows) <= MAX_ROWS)
    result = []
    for row in rows:
        require(isinstance(row, dict))
        target = row.get("agent")
        require(address(target) and namespace(target) == main["namespace"] and target != main["agent"])
        result.append(target)
    return result


def send(reference, target, key, screenshot=None):
    require(uuid(key), "invalid")
    require(address(target), "recipient")
    signal.alarm(5)
    try:
        body = sys.stdin.buffer.read(64001)
        text = body.decode("utf-8")
    except UnicodeError:
        raise WireError("message") from None
    finally:
        signal.alarm(0)
    require(len(text) <= 16000 and "\0" not in text and (text.strip() or (screenshot and not text)), "message")
    main = sender(reference)
    require(target in contacts(main), "recipient")
    args = ["--profile", main["profile"], "send", target, "--idempotency-key", key]
    if screenshot is not None:
        from capture import CaptureError, screenshot_path
        try:
            args.extend(["--file", str(screenshot_path(screenshot))])
        except CaptureError:
            raise WireError("screenshot") from None
    require(sender(reference) == main, "sender")
    try:
        result = client(*args, body=body, timeout=35)
        message = result.get("message")
        require(isinstance(message, dict) and uuid(message.get("id")))
        require(message.get("sender") == main["agent"] and message.get("recipient") == target)
        return dict(id=message["id"])
    except (WireError, OSError, ValueError, RecursionError):
        # A failed receipt is not evidence that the server discarded the message.
        raise WireError("uncertain") from None


def delivery(reference, mid):
    require(uuid(mid), "invalid")
    main = sender(reference)
    data = client("--profile", main["profile"], "delivery", mid)
    require(data.get("message_id") == mid)
    for field, stage in (("reply_in_thread_at", "replied"), ("read_at", "read"),
                         ("delivered_at", "delivered"), ("created_at", "saved")):
        stamp = data.get(field)
        if stamp is not None:
            require(isinstance(stamp, str) and len(stamp) <= 40 and datetime.fromisoformat(stamp).tzinfo)
            return dict(stage=stage)
    raise WireError("failed")


def run(args):
    match args:
        case ["status"]:
            return status()
        case ["contacts", reference]:
            return dict(contacts=contacts(sender(reference)))
        case ["send", ref, target, key, *files] if len(files) <= 1:
            return send(ref, target, key, *files)
        case ["delivery", reference, mid]:
            return delivery(reference, mid)
    raise WireError("invalid")


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, expired)
    try:
        response = dict(ok=True, **run(sys.argv[1:]))
    except WireError as exc:
        response = dict(ok=False, error=str(exc))
    except (OSError, sqlite3.Error, ValueError, TypeError, RecursionError, ImportError):
        response = dict(ok=False, error="failed")
    print(json.dumps(response, separators=(",", ":")))
