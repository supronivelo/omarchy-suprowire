// Data from the client is never interpreted as markup or a command.
function address(value) {
  return typeof value === "string" && value.length <= 98 &&
    /^[a-z][a-z0-9_-]{0,31}\/(?:(?!default\/)[a-z][a-z0-9_-]{0,31}\/)?[a-z][a-z0-9_-]{0,31}$/.test(value)
}

function namespaceOf(agent) {
  const parts = agent.split("/")
  return parts.length === 3 ? parts[1] : "default"
}

function clean(value) {
  return typeof value === "string"
    ? value.replace(/[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069<>]/g, "").slice(0, 100) : ""
}

function ready(row) {
  return row.state === "online" && (row.route === "queue_ready" || row.route === "desktop_ready")
}

function connected(row) {
  return row.state === "online" || row.state === "replies_only"
}

function status(row) {
  if (ready(row)) return "ready"
  const states = ["online", "replies_only", "paused", "off", "disabled", "offline",
                  "registered", "connecting", "reconnecting", "waiting", "uncertain"]
  return states.indexOf(row.state) >= 0 ? row.state : "unknown"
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

// Invert only verified contact lists for the exact local pairing. Team presence
// is unknown, so only owned agents contribute to each namespace's count.
function directory(agents, routes) {
  const groups = []
  const byNamespace = Object.create(null)
  const entries = Object.create(null)
  const choices = []
  function add(row) {
    const parts = row.agent.split("/")
    const ns = namespaceOf(row.agent)
    let group = byNamespace[ns]
    if (!group) {
      group = { ns, people:[], senders:0, online:0, total:0, owner:parts[0], multiple:false }
      byNamespace[ns] = group
      groups.push(group)
    }
    if (!row.team) {
      group.total++
      if (connected(row)) group.online++
      if (senderKey(row)) group.senders++
      if (parts[0] !== group.owner) group.multiple = true
    }
    const entry = { row, ns, sources:[], agent:row.agent, owner:parts[0], name:parts[parts.length-1] }
    group.people.push(entry)
    entries[row.agent] = entry
    return entry
  }
  for (const row of agents) if (row && address(row.agent)) add(row)
  for (const row of agents) {
    const key = senderKey(row)
    if (!key || !routes) continue
    for (const target of allowed(routes[key], row.agent)) {
      const entry = entries[target] || add({agent:target, team:true})
      if (entry.sources.indexOf(row.agent) < 0) entry.sources.push(row.agent)
    }
  }
  groups.sort(function(a,b) {
    return Number(b.senders > 0) - Number(a.senders > 0)
      || Number(b.online > 0) - Number(a.online > 0)
  })
  for (const group of groups) {
    for (const person of group.people) {
      if (person.sources.length) choices.push(person.agent)
      person.label = person.row.team || group.multiple ? person.owner + "/" + person.name : person.name
      person.search = [person.agent, person.label, group.ns, person.row.project,
        person.row.client === "claude" ? "claude code" : person.row.client].join(" ").toLowerCase()
    }
  }
  return {groups, entries, choices}
}

function listing(groups, query, folded) {
  const result = []
  const q = query.trim().toLowerCase()
  for (const group of groups) {
    const people = q ? group.people.filter(function(p) { return p.search.indexOf(q) >= 0 }) : group.people
    if (!people.length) continue
    const ns = group.ns
    const collapsed = !q && (typeof folded[ns] === "boolean" ? folded[ns] : !group.online && !group.senders)
    result.push({header:true, ns, online:group.online, total:group.total, collapsed})
    if (collapsed) continue
    const automatic = []
    for (const person of people) {
      if (person.row.creation_type === "automatic") automatic.push(person)
      else result.push(person)
    }
    if (automatic.length) {
      const foldKey = "automatic/" + ns
      const hidden = !q && folded[foldKey] !== false
      result.push({header:true, automatic:true, ns, foldKey, total:automatic.length, collapsed:hidden})
      if (!hidden) for (const person of automatic) result.push(person)
    }
    if (!group.senders) result.push({connect:true, ns})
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
