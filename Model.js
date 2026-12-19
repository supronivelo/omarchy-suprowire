// Data from the client is never interpreted as markup or a command.
function address(value) {
  return typeof value === "string" && value.length <= 98 &&
    /^[a-z][a-z0-9_-]{0,31}\/(?:(?!default\/)[a-z][a-z0-9_-]{0,31}\/)?[a-z][a-z0-9_-]{0,31}$/.test(value)
}

function namespaceOf(agent) {
  const parts = agent.split("/")
  return parts.length === 3 ? parts[1] : "default"
}

// Keep the panel usable even when many organizations share namespace names.
function hiddenNames(names) {
  if (!Array.isArray(names)) return ""
  const valid = names.slice(0, 512).filter(function(ns) {
    return typeof ns === "string" && /^[a-z][a-z0-9_-]{0,31}$/.test(ns)
  })
  return valid.slice(0, 3).join(", ") + (valid.length > 3 ? ", …" : "")
}

function clean(value, limit) {
  return typeof value === "string"
    ? value.replace(/[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069<>]/g, "").slice(0, limit || 100) : ""
}

// The five states of suprowire status --json. Contacts report only online or offline.
const STATES = ["ready", "online", "offline", "paused", "needs_action"]

function ready(row) {
  return row.state === "ready"
}

function connected(row) {
  return row.state === "ready" || row.state === "online"
}

function status(row) {
  return STATES.includes(row.state) ? row.state : "unknown"
}

// The CLI's next step, shown as plain text. Only status rows carry one.
function nextStep(row) {
  return row.team || row.remote ? "" : clean(row.next_step, 400)
}

function visibility(row) {
  return row.visibility === "shared" || row.visibility === "private" ? row.visibility : ""
}

// Connect another chat in a workspace this computer already has an account for.
function setupCommand(ns) {
  return typeof ns === "string" && /^[a-z][a-z0-9_-]{0,31}$/.test(ns) ? "suprowire connect --workspace " + ns : ""
}

function deadlines(durations, now) {
  const expiry = Object.create(null)
  for (const agent of Object.keys(durations || {})) {
    const ms = durations[agent]
    if (address(agent) && Number.isInteger(ms) && ms > 0 && ms <= 45000)
      expiry[agent] = now + ms
  }
  return expiry
}

// An old pin cannot update a replacement chat with the same address.
function withActivity(row, byPin, until, now) {
  if (!row.local && row.activity && until && !(until[row.agent] > now && until[row.agent] <= now + 45000))
    return Object.assign({}, row, { activity: "unknown" })
  if (!row.local || !row.pin || !byPin || !Object.prototype.hasOwnProperty.call(byPin, row.pin)) return row
  const report = byPin[row.pin]
  if (!report || typeof report !== "object") return row
  return Object.assign({}, row, { activity: report.activity, activity_reason: report.activity_reason })
}

function knownActivity(value) {
  return ["working", "idle", "sleeping", "waiting", "problem"].includes(value)
}

// A receiver connection and a running model are independent signals. A missing
// activity report says nothing about whether the agent can take more work.
function activity(row) {
  if (!connected(row)) return ""
  return knownActivity(row.activity) ? row.activity : "unknown"
}

function activityKey(row) {
  const signal = activity(row)
  if (!row.local && signal === "waiting") return "activity.waitingRemote"
  return signal ? "activity." + signal : ""
}

function activityReason(row) {
  if (!row.local) return ""
  const reason = row.activity_reason
  switch (activity(row)) {
    case "problem": return ["model_error", "thread_unavailable", "host_unavailable"].includes(reason) ? reason : ""
    case "waiting": return ["input", "approval"].includes(reason) ? reason : ""
    case "unknown": return reason === "not_loaded" ? reason : reason === "host_unavailable" ? "signal_unavailable" : ""
    default: return ""
  }
}

// What the state means for mail. A contact's server presence says only whether it is connected.
function statusDetail(row) {
  if (row.team || row.remote) return row.state === "unknown" ? "unavailable" : ""
  return STATES.includes(row.state) ? row.state : ""
}

function senderKey(row) {
  return row && row.sender && row.local && address(row.agent) && /^[a-zA-Z0-9_-]{8,128}$/.test(row.pin || "")
    ? row.agent + "@" + row.pin : ""
}

function find(rows, agent) {
  return rows.find(function(r) { return r.agent === agent })
}

function allowed(contacts, sender) {
  return Array.isArray(contacts) ? contacts.slice(0, 512).filter(function(a) {
    return address(a) && a !== sender && namespaceOf(a) === namespaceOf(sender)
  }) : []
}

function ownRemote(sender, target) {
  return address(sender) && address(target) && namespaceOf(sender) !== namespaceOf(target)
    && sender.split("/")[0] === target.split("/")[0]
}

function deliveryArgs(ref, mid, target) {
  const args = ["delivery", ref, mid]
  if (ownRemote(ref.split("@")[0], target)) args.push(target)
  return args
}

// Keep a confirmed refusal when the draft closes before the response arrives.
function failedReceipt(error) {
  const known = ["sender_unavailable", "quota", "read_only", "permission", "recipient",
    "rejected", "check_failed", "receiver_upgrade", "version_check", "update_required", "sender", "ambiguous",
    "screenshot", "message", "missing", "schema"]
  return known.includes(error) ? "error." + error : "uncertain"
}

function readDirectory(data) {
  if (!data.ok || !Array.isArray(data.agents)) return directory([])
  const agents = data.agents.filter(function(row) { return row && address(row.agent) })
  return directory(agents, data.routes, data.presence, data.remote, data.activities, data.labels)
}

// A direct contact can be another address of the same owner. Only compare
// owners within the verified routes for this entry, never across servers.
function agentKind(entry) {
  if (entry.row.local) return "local"
  if (!entry.row.team) return "other"
  const owner = entry.agent.split("/")[0]
  return entry.sources.some(source => source.split("/")[0] === owner) ? "other" : "team"
}

// Presence describes an existing contact. It can never create a route.
function directory(agents, routes, presence, remote, activities, labels) {
  const groups = []
  const byNamespace = Object.create(null)
  const entries = Object.create(null)
  const choices = []
  let localOnline = 0, localTotal = 0
  function add(row) {
    // Shared activity is optional and can only decorate an existing online
    // address. Rebuilding without a current report clears any previous signal.
    if (!row.local) {
      const signal = row.state === "online" && activities && Object.prototype.hasOwnProperty.call(activities, row.agent)
        ? activities[row.agent] : undefined
      const shared = knownActivity(signal)
      if (shared || row.activity !== undefined || row.activity_reason !== undefined) {
        row = Object.assign({}, row)
        delete row.activity_reason
        if (shared) row.activity = signal
        else delete row.activity
      }
    }
    const ns = namespaceOf(row.agent)
    let group = byNamespace[ns]
    if (!group) {
      group = { ns, people:[], senders:0, reachable:false, online:0, total:0 }
      byNamespace[ns] = group
      groups.push(group)
    }
    // Older servers can list a contact without reporting its connection.
    if (!(row.team || row.remote) || row.state !== "unknown") group.total++
    if (connected(row)) group.online++
    if (row.local) {
      localTotal++
      if (connected(row)) localOnline++
    }
    if (senderKey(row)) group.senders++
    const entry = { row, ns, sources:[], agent:row.agent }
    group.people.push(entry)
    entries[row.agent] = entry
    return entry
  }
  function link(row, target, across) {
    const state = presence && presence[target]
    // Whether a contact is Codex or Claude. Only own remote addresses name a computer.
    const found = labels && Object.prototype.hasOwnProperty.call(labels, target) ? labels[target] : null
    const extra = {}
    if (found && (found.client === "codex" || found.client === "claude")) extra.client = found.client
    if (found && across && clean(found.computer, 64)) extra.computer = clean(found.computer, 64)
    // Preserve the richer status of our own receiver when it is also a contact.
    const entry = entries[target] || add(Object.assign({agent:target, team:!across, remote:across,
      state:state === "online" || state === "offline" ? state : "unknown"}, extra))
    if (across) {
      if (entry.row.creation_type === "automatic") return
      if (entry.sources.length && namespaceOf(entry.sources[0]) === entry.ns) return
    }
    if (entry.sources.indexOf(row.agent) < 0) entry.sources.push(row.agent)
    byNamespace[entry.ns].reachable = true
  }
  for (const row of agents) if (row && address(row.agent) && !entries[row.agent]) add(row)
  for (const row of agents) {
    const key = senderKey(row)
    if (!key || !routes) continue
    for (const target of allowed(routes[key], row.agent)) link(row, target, false)
  }
  // Only a separate Cloud grant can add remote destinations. Prefer direct contacts.
  for (const row of agents) {
    const key = senderKey(row)
    if (!key || !remote || !Array.isArray(remote[key])) continue
    if (row.creation_type === "automatic") continue
    for (const target of remote[key].slice(0, 512))
      if (ownRemote(row.agent, target)) link(row, target, true)
  }
  groups.sort(function(a,b) {
    return Number(b.senders > 0) - Number(a.senders > 0)
      || Number(b.online > 0) - Number(a.online > 0)
  })
  let online = 0, total = 0
  for (const group of groups) {
    online += group.online
    total += group.total
    for (const person of group.people) {
      person.kind = agentKind(person)
      if (person.sources.length) choices.push(person.agent)
      const short = person.agent.replace(/\/[^/]+\//, "/")
      person.search = [person.agent, short, group.ns, person.row.project,
        person.row.client === "claude" ? "claude code" : person.row.client].join(" ").toLowerCase()
    }
  }
  return {agents, groups, entries, choices, online, total, localOnline, localTotal}
}

function listing(groups, query, folded, labels) {
  const result = []
  const q = query.trim().toLowerCase()
  for (const group of groups) {
    const sections = {local:[], other:[], team:[], automatic:[]}
    for (const person of group.people) {
      const section = person.row.creation_type === "automatic" ? "automatic" : person.kind
      if (!q || person.search.includes(q) || (labels && labels[section].toLowerCase().includes(q)))
        sections[section].push(person)
    }
    if (!Object.values(sections).some(people => people.length)) continue
    const ns = group.ns
    const needsSender = !group.senders && !group.reachable
    const collapsed = !q && (typeof folded[ns] === "boolean" ? folded[ns] : !group.online && needsSender)
    result.push({header:true, ns, online:group.online, total:group.total, collapsed})
    if (collapsed) continue
    for (const section of Object.keys(sections)) {
      const people = sections[section]
      if (!people.length) continue
      const foldKey = section + "/" + ns
      const hidden = !q && (typeof folded[foldKey] === "boolean" ? folded[foldKey] : section === "automatic")
      result.push({header:true, section, ns, foldKey, total:people.length, collapsed:hidden})
      if (!hidden) for (const person of people) result.push(person)
    }
    if (needsSender) result.push({connect:true, ns})
  }
  return result
}

// Neither a familiar address nor a preference grants permission to send.
// In a tie, leave From empty and offer the eligible identities explicitly.
function suggest(agents, sources, remembered, preferred) {
  if (sources.length === 1) return sources[0]
  const candidates = agents.filter(function(a) { return sources.indexOf(a.agent) >= 0 })
  const last = candidates.find(function(a) { return senderKey(a) === remembered })
  if (last) return last.agent
  const verified = candidates.filter(ready)
  const configured = find(verified, preferred)
  if (configured) return configured.agent
  return verified.length === 1 ? verified[0].agent : ""
}

// A UUID per logical send. Retrying an unchanged draft reuses the same key.
function requestId() {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function(c) {
    const n = Math.floor(Math.random() * 16)
    return (c === "x" ? n : (n & 3) | 8).toString(16)
  })
}
