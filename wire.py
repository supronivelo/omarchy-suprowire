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
# Only desktop send reserves these codes for definitive rejections.
DESKTOP_REJECTIONS = {
    20: "sender_unavailable", 21: "quota", 22: "read_only", 23: "permission",
    24: "recipient", 25: "rejected", 26: "check_failed", 27: "receiver_upgrade",
}


class WireError(Exception):
    """Only these static error codes may cross the bridge."""


class SendRejected(WireError):
    """The CLI confirmed it did not submit this message."""


def require(condition, code="failed"):
    if not condition:
        raise WireError(code)


def expired(*_):
    raise WireError("timeout")


def binary():
    exe = shutil.which("suprowire") or shutil.which(str(Path.home() / ".local/bin/suprowire"))
    require(exe, "missing")
    return exe


def output(*args, body=b"", timeout=12):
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
                    [proc.stdout], [] if proc.stdin.closed else [proc.stdin], [], left,
                )
                if writable:
                    # A write of at most PIPE_BUF cannot block after select().
                    try:
                        sent = os.write(proc.stdin.fileno(), body[:select.PIPE_BUF])
                        body = body[sent:]
                    except BrokenPipeError:
                        # The CLI can reject a pairing before consuming stdin.
                        proc.stdin.close()
                    if not body:
                        proc.stdin.close()
                if readable:
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    data.extend(chunk)
                    require(len(data) <= MAX_JSON)
            code = proc.wait(timeout=max(0, deadline - time.monotonic()))
            # Clap rejects this fixed, argument-free subcommand with exit 2
            # on older clients. Runtime failures must keep polling.
            if code == 2 and args == ("activity",):
                raise WireError("activity_unsupported")
            if (code in DESKTOP_REJECTIONS and len(args) >= 3
                    and args[0] == "desktop" and args[2] == "send"):
                raise SendRejected(DESKTOP_REJECTIONS[code])
            require(not body and code == 0)
        except subprocess.TimeoutExpired:
            raise WireError("timeout") from None
        finally:
            if proc.poll() is None:
                proc.kill()
    return data


def client(*args, body=b"", timeout=12):
    result = json.loads(output(*args, body=body, timeout=timeout))
    require(isinstance(result, dict))
    return result


def client_supports(minimum, timeout=1):
    """False for a known older client, None if the probe failed."""
    try:
        version = output("--version", timeout=timeout).strip()
    except (WireError, OSError):
        return None
    match = re.fullmatch(rb"suprowire (\d{1,5})\.(\d{1,5})\.(\d{1,5})(-[A-Za-z0-9.-]{1,64})?", version)
    if not match:
        return None
    return not match[4] and tuple(map(int, match.groups()[:3])) >= minimum


def desktop_supported(timeout=1):
    return client_supports((1, 7, 0), timeout)


def address(value):
    return isinstance(value, str) and ADDRESS.fullmatch(value) is not None


def namespace(agent):
    return agent.split("/")[1] if agent.count("/") == 2 else "default"


def own_remote(main, target):
    return (address(target) and namespace(target) != main["namespace"]
            and target.split("/")[0] == main["agent"].split("/")[0])


def uuid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def display_text(text):
    require(isinstance(text, str))
    # Keep comparisons like "< 5" intact. QML only renders these strings as plain text.
    return "".join(c for c in " ".join(text.split()) if c.isprintable()).strip()


def attention(details):
    """The CLI owns the durable queue. Never consult a server or a pairing profile."""
    try:
        rows = client("attention", "list", timeout=3).get("questions")
    except WireError as exc:
        # Probe only after a rejection. A successful poll needs one CLI process,
        # and an older client can start returning questions on its very next poll.
        if str(exc) == "failed" and client_supports((2, 1, 0)) is False:
            return dict(count=0, questions=[])
        raise
    require(isinstance(rows, list) and len(rows) <= MAX_ROWS)
    questions, seen = [], set()
    for row in rows:
        require(isinstance(row, dict) and uuid(row.get("id")) and row["id"] not in seen)
        seen.add(row["id"])
        require(address(row.get("agent")) and row.get("client") in ("codex", "claude"))
        created = row.get("created_at")
        require(type(created) is int and 0 < created <= 253402300799999)
        project = Path(display_text(row.get("project"))).name
        question = display_text(row.get("question"))
        require(question)
        # A closed panel only needs the count. Keep paths, links and session IDs out of QML.
        if details:
            questions.append(dict(id=row["id"], agent=row["agent"], client=row["client"],
                                  project=project[:80], question=question[:1024], created_at=created))
    questions.sort(key=lambda question: question["created_at"])
    return dict(count=len(rows), questions=questions)


def open_question(qid):
    require(uuid(qid), "invalid")
    # The CLI resolves the local destination. Never accept a command, URL or path here.
    opened = client("attention", "open", qid, timeout=5).get("opened")
    require(type(opened) is bool)
    return dict(opened=opened)


def database():
    base = os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state"
    state = Path(os.getenv("SUPROWIRE_STATE_DIR") or Path(base) / "suprowire")
    return state.absolute() / "bindings.db"


def bindings(origins=None):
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
        servers = "SELECT namespace, origin FROM accounts UNION SELECT namespace, origin FROM bindings"
        ambiguous = {row[0] for row in conn.execute(f"""
            SELECT namespace FROM ({servers}) GROUP BY namespace HAVING count(*) > 1 LIMIT ?
        """, (MAX_ROWS + 1,))}
        require(len(ambiguous) <= MAX_ROWS)
        if origins is not None:
            # Keep organization pins private. Do not change the columns hashed by binding().
            origins.update(conn.execute(f"SELECT namespace, min(origin) FROM ({servers}) "
                                        "GROUP BY namespace LIMIT ?", (MAX_ROWS + 1,)))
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


ACTIVITY = ("working", "idle", "sleeping", "waiting", "problem")
REASONS = ("thread_unavailable", "model_error", "host_unavailable", "approval", "input", "not_loaded")


def activity():
    """Join local observations to the exact pairing, never just a display name."""
    if not database().exists():
        return dict(activity={})
    rows = client("activity", timeout=3).get("bindings")
    require(isinstance(rows, list) and len(rows) <= MAX_ROWS)
    mains, ambiguous = bindings()
    reports = {}
    for row in rows:
        require(isinstance(row, dict) and address(row.get("agent")))
        agent = row["agent"]
        main = mains.get(agent)
        if (not main or namespace(agent) in ambiguous or main["generation"] != row.get("generation")
                or main["host"] != row.get("client")):
            continue
        pin = main["pin"]
        require(pin not in reports)
        state, reason = row.get("activity"), row.get("activity_reason")
        reports[pin] = dict(activity=state if state in ACTIVITY else "unknown",
                            activity_reason=reason if reason in REASONS else "unknown")
    return dict(activity=reports)


def shared(row):
    state, ttl = row.get("activity"), row.get("activity_ttl")
    if row.get("state") == "online" and state in ACTIVITY and type(ttl) is int and 1 <= ttl <= 45:
        return state, ttl
    return None


class Contacts(dict):
    """Optional reports are not part of the routing or presence maps."""
    def __init__(self):
        super().__init__()
        self.reports = {}


def snapshot(origins=None, reports=None):
    binary()
    if not database().exists():
        return dict(agents=[], unavailable=0, ambiguous=[]), {}
    overview = client("status")
    rows = overview.get("bindings")
    unavailable = overview.get("unavailable_accounts", 0)
    require(type(unavailable) is int and 0 <= unavailable <= MAX_ROWS)
    require(isinstance(rows, list) and len(rows) <= MAX_ROWS)
    mains, ambiguous = bindings(origins)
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
        if not local and reports is not None and (report := shared(row)):
            reports[agent] = report
        agents.append(item)
    hidden = sorted(ns for ns in ambiguous if isinstance(ns, str) and re.fullmatch(NAME, ns))
    return dict(agents=agents, unavailable=unavailable, ambiguous=hidden), mains


def status():
    return snapshot()[0]


def sender(reference, remote=None):
    agent, sep, pin = reference.partition("@")
    require(address(agent), "sender")
    origins = {} if remote is not None else None
    mains, ambiguous = bindings(origins)
    require(namespace(agent) not in ambiguous, "ambiguous")
    main = mains.get(agent)
    require(main and (not sep or pin == main["pin"]), "sender")
    if remote is not None:
        require(sep and own_remote(main, remote), "recipient")
        ns = namespace(remote)
        require(len(origins) <= MAX_ROWS, "ambiguous")
        origin = origins[main["namespace"]]
        require(origin and ns not in ambiguous and origins.get(ns, origin) == origin, "ambiguous")
    return main


def contacts(main, *, timeout=12):
    identity = client("--profile", main["profile"], "contacts", timeout=timeout)
    return checked_contacts(main, identity)


def remote_contacts(main, *, timeout=12):
    identity = client("desktop", main["generation"], "contacts", timeout=timeout)
    require(type(identity.get("truncated")) is bool)
    hidden = identity.get("hidden", 0)
    require(type(hidden) is int and 0 <= hidden <= MAX_ROWS)
    return checked_contacts(main, identity, remote=True), identity["truncated"], hidden


def checked_contacts(main, identity, *, remote=False):
    for field in ("agent", "namespace", "agent_id", "namespace_id"):
        require(type(identity.get(field)) is type(main[field]) and identity[field] == main[field], "sender")
    rows = identity.get("contacts")
    require(isinstance(rows, list) and len(rows) <= MAX_ROWS)
    result = Contacts()
    for row in rows:
        require(isinstance(row, dict))
        target = row.get("agent")
        state = row.get("state")
        if remote:
            require(own_remote(main, target))
        else:
            require(address(target) and namespace(target) == main["namespace"] and target != main["agent"])
        # Older servers return only the address. Missing presence never blocks a send.
        presence = state if state in ("online", "offline") else None
        report = shared(row)
        if target in result:
            # Keep one verified route. Conflicting observations are unknown,
            # even if a third copy repeats the original state.
            if result[target] != presence:
                result[target] = None
            if result.reports.get(target) != report:
                result.reports.pop(target, None)
            continue
        result[target] = presence
        if report:
            result.reports[target] = report
    return result


def directory():
    """Fetch one verified directory for both the tooltip and the panel."""
    origins = {}
    started = time.monotonic()
    reports = {}
    summary, mains = snapshot(origins, reports)
    senders = [mains[row["agent"]] for row in summary["agents"] if row["sender"]]
    routes, remote, presence, remembered = {}, {}, {}, {}
    partial = bool(summary["unavailable"] or None in mains.values()
                   or len(senders) > DIRECTORY_PROFILES)
    result = dict(**summary, routes=routes, presence=presence, remembered=remembered, partial=False)
    remaining = MAX_JSON - len(json.dumps(result, separators=(",", ":"))) - 1024
    deadline = time.monotonic() + DIRECTORY_SECONDS

    def lookup(main, method):
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        try:
            return method(main, timeout=min(left, CONTACT_SECONDS))
        except (WireError, OSError, ValueError, TypeError, RecursionError):
            return None

    def record(table, ref, found, original=None):
        nonlocal partial, remaining
        # Charge for whole routes and only for newly reported statuses and preferences.
        targets = list(found)
        added = {a: state for a, state in found.items() if state and a not in presence}
        spaces = {namespace(ref)} if table is routes else {namespace(t) for t in targets}
        saved = {ns: ref for ns in spaces if ns not in remembered and preferences.matches(ns, ref)}
        size = len(json.dumps({ref: targets}, separators=(",", ":"))) - 2 + bool(table)
        for extra, current in ((added, presence), (saved, remembered)):
            if extra:
                size += len(json.dumps(extra, separators=(",", ":"))) - 2 + bool(current)
        if size > remaining:
            partial = True
            return
        remaining -= size
        table[ref] = targets
        details = getattr(found if original is None else original, "reports", {})
        for target in added:
            if target in details:
                reports.setdefault(target, details[target])
        presence.update(added)
        remembered.update(saved)

    # Local contacts get first use of the shared time and response budgets.
    batch = senders[:DIRECTORY_PROFILES]
    with ThreadPoolExecutor(max_workers=DIRECTORY_WORKERS) as pool:
        for main, found in zip(batch, pool.map(lambda m: lookup(m, contacts), batch)):
            if found is None:
                partial = True
                continue
            ref = main["agent"] + "@" + main["pin"]
            record(routes, ref, found)

        # The same recipient name can occur in two organizations, even when
        # neither workspace has a local profile. Collect both before publishing.
        left = deadline - time.monotonic()
        supported = False
        if routes and (len(origins) > MAX_ROWS or left <= 0):
            # Never use a partial organization index to resolve remote recipients.
            partial = True
        elif routes:
            supported = desktop_supported(timeout=min(1, left))
            if supported is None:
                partial = True
        if supported:
            native = {a for targets in routes.values() for a in targets}
            hidden = set(summary["ambiguous"])
            local = set(origins)
            # If a second organization cannot answer, a remote-only name
            # might cease to be unique when it comes back. Keep known local
            # workspaces and hide uncertain destinations for that owner.
            incomplete, truncated_refs = {}, set()
            pending = {}
            sources = [mains[ref.partition("@")[0]] for ref in routes]
            for ref, answer in zip(routes, pool.map(lambda m: lookup(m, remote_contacts), sources)):
                if answer is None:
                    partial = True
                    continue
                found, truncated, skipped = answer
                if skipped:
                    partial = True
                if truncated:
                    truncated_refs.add(ref)
                    partial = True
                origin = origins.get(namespace(ref))
                if not origin:
                    partial = True
                    continue
                for target in found:
                    ns = namespace(target)
                    if origins.setdefault(ns, origin) != origin:
                        hidden.add(ns)
                pending[ref] = found
            # Make remote-only conflicts visible even when all lookups succeeded.
            for main in senders:
                ref = main["agent"] + "@" + main["pin"]
                if ref not in pending or ref in truncated_refs:
                    owner = main["agent"].split("/")[0]
                    incomplete.setdefault(owner, set()).add(origins.get(main["namespace"]))
            notices = sorted(hidden)[:MAX_ROWS]
            cost = len(json.dumps(notices, separators=(",", ":")))
            if cost <= remaining:
                result["ambiguous"] = notices
                remaining -= cost
            else:
                partial = True
            for ref, found in pending.items():
                other_unknown = incomplete.get(ref.split("/")[0], set()) - {origins[namespace(ref)]}
                extra = {a: state for a, state in found.items()
                         if a not in native and namespace(a) not in hidden
                         and (not other_unknown or namespace(a) in local)}
                if extra:
                    record(remote, ref, extra, found)
    result["partial"] = partial
    if remote:
        result["remote"] = remote
    # Never displace a contact or reveal a workspace absent from this directory.
    spaces = {namespace(row["agent"]) for row in summary["agents"]}
    spaces.update(namespace(target) for targets in remote.values() for target in targets)
    folded = preferences.load_folds(spaces)
    if len(json.dumps(folded, separators=(",", ":"))) <= remaining:
        result["folded"] = folded
        remaining -= len(json.dumps(folded, separators=(",", ":")))
    # Discount the entire lookup duration. Activity is disposable and must
    # never take space away from valid recipients, preferences or routes.
    elapsed = time.monotonic() - started
    signals, deadlines = {}, {}
    for target, (state, ttl) in reports.items():
        left = int((ttl - elapsed) * 1000)
        if left > 0:
            signals[target] = state
            deadlines[target] = left
    extra = dict(activities=signals, validForMs=deadlines)
    if signals and len(json.dumps(extra, separators=(",", ":"))) <= remaining:
        result.update(extra)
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
    remote = target if namespace(reference) != namespace(target) else None
    main = sender(reference, remote)
    if remote:
        supported = desktop_supported()
        require(supported is not None, "version_check")
        require(supported, "version_required")
        require(target in remote_contacts(main)[0], "recipient")
        args = ["desktop", main["generation"], "send", target, "--from", main["agent"]]
    else:
        require(target in contacts(main), "recipient")
        args = ["--profile", main["profile"], "send", target]
    args.extend(["--idempotency-key", key])
    if screenshot is not None:
        from capture import CaptureError, screenshot_path
        try:
            args.extend(["--file", str(screenshot_path(screenshot))])
        except CaptureError:
            raise WireError("screenshot") from None
    require(sender(reference, remote) == main, "sender")
    try:
        result = client(*args, body=body, timeout=35)
        message = result.get("message")
        require(isinstance(message, dict) and uuid(message.get("id")))
        require(message.get("recipient") == target)
        author = message.get("sender")
        if remote:
            # New Cloud conversations use the selected main address. An
            # earlier client or a retry can still return a private route.
            require(result.get("source") == main["agent"] and (
                author == main["agent"] or (own_remote(main, author)
                and namespace(author) == namespace(target) and author != target)))
        else:
            require(author == main["agent"])
        preferences.remember(namespace(target), main["agent"] + "@" + main["pin"])
        return dict(id=message["id"])
    except SendRejected:
        raise
    except (WireError, OSError, ValueError, RecursionError):
        # A failed receipt is not evidence that the server discarded the message.
        raise WireError("uncertain") from None


def delivery(reference, mid, remote=None):
    require(uuid(mid), "invalid")
    main = sender(reference, remote)
    if remote:
        data = client("desktop", main["generation"], "delivery", mid)
        require(data.get("recipient") == remote)
    else:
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
        case ["attention", mode] if mode in ("list", "count"):
            return attention(mode == "list")
        case ["attention", "open", qid]:
            return open_question(qid)
        case ["activity"]:
            return activity()
        case ["status"]:
            return status()
        case ["directory"]:
            return directory()
        case ["contacts", reference]:
            return dict(contacts=list(contacts(sender(reference))))
        case ["send", ref, target, key, *files] if len(files) <= 1:
            return send(ref, target, key, *files)
        case ["delivery", reference, mid, *targets] if len(targets) <= 1:
            return delivery(reference, mid, *targets)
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
