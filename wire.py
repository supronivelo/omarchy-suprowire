"""Small JSON bridge to the installed SuproWire client. No chat credentials in QML."""

import hashlib
import json
import os
import re
import select
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from uuid import UUID

import preferences

MAX_JSON = 1024 * 1024
MAX_ROWS = 512
DIRECTORY_WORKERS = 4
DIRECTORY_PROFILES = 64
DIRECTORY_SECONDS = 6
CONTACT_SECONDS = 3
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
    """Budget each child independently, including pipe I/O in directory workers."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        [binary(), *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            data = bytearray()
            if not body:
                proc.stdin.close()
            while True:
                left = deadline - time.monotonic()
                require(left > 0, "timeout")
                readable, writable, _ = select.select(
                    [proc.stdout], [proc.stdin] if body else [], [], left,
                )
                if writable:
                    # A write of at most PIPE_BUF cannot block after select().
                    sent = os.write(proc.stdin.fileno(), body[:select.PIPE_BUF])
                    body = body[sent:]
                    if not body:
                        proc.stdin.close()
                if readable:
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    data.extend(chunk)
                    require(len(data) <= MAX_JSON)
            require(not body and proc.wait(timeout=max(0, deadline - time.monotonic())) == 0)
        except subprocess.TimeoutExpired:
            raise WireError("timeout") from None
        finally:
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
        conn.execute("BEGIN")
        require(conn.execute("PRAGMA user_version").fetchone()[0] in (6, 7), "schema")
        # Schema 7 lets several organizations use one namespace. Match the
        # client's unique_origin check before using an address as a lookup key.
        ambiguous = {row[0] for row in conn.execute("""
            SELECT namespace FROM (
                SELECT namespace, origin FROM accounts
                UNION SELECT namespace, origin FROM bindings
            ) GROUP BY namespace HAVING count(*) > 1 LIMIT ?
        """, (MAX_ROWS + 1,))}
        require(len(ambiguous) <= MAX_ROWS)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""
            SELECT agent, host, namespace, agent_id, namespace_id, profile, generation
            FROM bindings WHERE session IS NOT NULL AND state NOT IN ('off','disabled')
            AND generation NOT IN (SELECT generation FROM work_senders) LIMIT ?
        """, (MAX_ROWS + 1,)).fetchall()
    require(len(rows) <= MAX_ROWS)
    result = {}
    for row in rows:
        if row["namespace"] in ambiguous:
            continue
        agent = row["agent"]
        if agent in result:
            # The address is ambiguous across servers. Never pick the first one.
            result[agent] = None
            continue
        result[agent] = binding(row)
    return result, ambiguous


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


def snapshot():
    binary()
    if not database().exists():
        return dict(agents=[], unavailable=0, ambiguous=[]), {}
    overview = client("status")
    rows = overview.get("bindings")
    unavailable = overview.get("unavailable_accounts", 0)
    require(type(unavailable) is int and 0 <= unavailable <= MAX_ROWS)
    require(isinstance(rows, list) and len(rows) <= MAX_ROWS)
    mains, ambiguous = bindings()
    # Status can predate our read transaction. The CLI marks namespaces
    # shared by multiple organizations with a server on every affected row.
    for row in rows:
        require(isinstance(row, dict) and address(row.get("agent")))
        if "server" in row:
            ambiguous.add(namespace(row["agent"]))
    agents, seen = [], set()
    for row in rows:
        agent = row["agent"]
        if namespace(agent) in ambiguous:
            continue
        require(agent not in seen)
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
        item = dict(agent=agent, client=host, state=state, route=route, project=project,
                    local=local, sender=eligible, pin=main["pin"] if eligible else "")
        origin = row.get("creation_type")
        if origin in ("manual", "generated", "automatic"):
            item["creation_type"] = origin
        agents.append(item)
    hidden = sorted(ns for ns in ambiguous if isinstance(ns, str) and re.fullmatch(NAME, ns))
    return dict(agents=agents, unavailable=unavailable, ambiguous=hidden), mains


def status():
    return snapshot()[0]


def sender(reference):
    agent, sep, pin = reference.partition("@")
    require(address(agent), "sender")
    mains, ambiguous = bindings()
    require(namespace(agent) not in ambiguous, "ambiguous")
    main = mains.get(agent)
    require(main and (not sep or pin == main["pin"]), "sender")
    return main


def contacts(main, *, timeout=12):
    identity = client("--profile", main["profile"], "contacts", timeout=timeout)
    for field in ("agent", "namespace", "agent_id", "namespace_id"):
        require(type(identity.get(field)) is type(main[field]) and identity[field] == main[field], "sender")
    rows = identity.get("contacts")
    require(isinstance(rows, list) and len(rows) <= MAX_ROWS)
    result = {}
    for row in rows:
        require(isinstance(row, dict))
        target = row.get("agent")
        require(address(target) and namespace(target) == main["namespace"] and target != main["agent"])
        # Older servers return only the address. Missing presence never blocks a send.
        state = row.get("state")
        result[target] = state if state in ("online", "offline") else None
    return result


def directory():
    """Only opened panels need the contacts reachable from each local sender."""
    summary, mains = snapshot()
    senders = [mains[row["agent"]] for row in summary["agents"] if row["sender"]]
    routes, presence = {}, {}
    partial = bool(summary["unavailable"] or None in mains.values()
                   or len(senders) > DIRECTORY_PROFILES)
    result = dict(**summary, routes=routes, presence=presence, partial=False)
    # Leave room for the envelope, sender preferences and trailing newline.
    remaining = MAX_JSON - len(json.dumps(result, separators=(",", ":"))) - 65536
    deadline = time.monotonic() + DIRECTORY_SECONDS

    def lookup(main):
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        try:
            return contacts(main, timeout=min(left, CONTACT_SECONDS))
        except (WireError, OSError, ValueError, TypeError, RecursionError):
            return None

    # Keep whole route lists. A verified empty list is different from a failed lookup.
    batch = senders[:DIRECTORY_PROFILES]
    with ThreadPoolExecutor(max_workers=DIRECTORY_WORKERS) as pool:
        for main, found in zip(batch, pool.map(lookup, batch)):
            if found is None:
                partial = True
                continue
            ref = main["agent"] + "@" + main["pin"]
            targets = list(found)
            # Charge for each full route list, but only once per reported status.
            added = {a: state for a, state in found.items() if state and a not in presence}
            size = len(json.dumps({ref: targets}, separators=(",", ":"))) - 2 + bool(routes)
            if added:
                size += len(json.dumps(added, separators=(",", ":"))) - 2 + bool(presence)
            if size > remaining:
                partial = True
                continue
            remaining -= size
            routes[ref] = targets
            presence.update(added)
    result["partial"] = partial
    result["remembered"] = {
        namespace(ref): ref for ref in routes if preferences.matches(namespace(ref), ref)
    }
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
        preferences.remember(main["namespace"], main["agent"] + "@" + main["pin"])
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
        case ["directory"]:
            return directory()
        case ["contacts", reference]:
            return dict(contacts=list(contacts(sender(reference))))
        case ["send", ref, target, key, *files] if len(files) <= 1:
            return send(ref, target, key, *files)
        case ["delivery", reference, mid]:
            return delivery(reference, mid)
    raise WireError("invalid")


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, expired)
    # Unwind child process context managers when Quickshell stops this request.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    try:
        response = dict(ok=True, **run(sys.argv[1:]))
    except WireError as exc:
        response = dict(ok=False, error=str(exc))
    except (OSError, sqlite3.Error, ValueError, TypeError, RecursionError, ImportError):
        response = dict(ok=False, error="failed")
    print(json.dumps(response, separators=(",", ":")))
