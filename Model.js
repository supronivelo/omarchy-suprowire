// Data from the client is never interpreted as markup or a command.
function address(value) {
  return typeof value === "string" && value.length <= 98 &&
    /^[a-z][a-z0-9_-]{0,31}(\/[a-z][a-z0-9_-]{0,31}){1,2}$/.test(value)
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
  return row && row.sender && row.local && /^[a-zA-Z0-9_-]{8,128}$/.test(row.pin || "")
    ? row.agent + "@" + row.pin : ""
}

function find(rows, agent) {
  return rows.find(function(r) { return r.agent === agent })
}

function allowed(contacts, sender) {
  return Array.isArray(contacts) ? contacts.slice(0, 512).filter(function(a) {
    return address(a) && a !== sender
  }) : []
}

function destinations(agents, contacts, sender) {
  const other = contacts.filter(function(a) { return !find(agents, a) })
  return agents.map(function(a) { return a.agent }).filter(function(a) {
    return a !== sender && contacts.indexOf(a) >= 0
  }).concat(other)
}

// A UUID per logical send. Retrying an unchanged draft reuses the same key.
function requestId() {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function(c) {
    const n = Math.floor(Math.random() * 16)
    return (c === "x" ? n : (n & 3) | 8).toString(16)
  })
}
