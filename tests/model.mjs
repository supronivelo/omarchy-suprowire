import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import test from "node:test"
import vm from "node:vm"

const read = file => readFileSync(new URL("../" + file, import.meta.url), "utf8")
const model = vm.createContext({})
vm.runInContext(read("Model.js"), model)

test("the five status states keep their meaning and only ready or online count as connected", () => {
  const labels = lang => JSON.parse(read("i18n/" + lang + ".json"))
  for (const state of ["ready", "online", "offline", "paused", "needs_action"]) {
    for (const row of [{local:true, state}, {local:false, state}]) {
      assert.equal(model.status(row), state)
      assert.equal(model.statusDetail(row), state)
      assert.equal(model.connected(row), state === "ready" || state === "online")
      assert.equal(model.ready(row), state === "ready")
    }
    for (const lang of ["en", "cs"]) {
      assert.ok(labels(lang)["state." + state])
      assert.ok(labels(lang)["detail." + state])
    }
  }
  assert.deepEqual(["ready", "online", "offline", "paused", "needs_action"].map(s => labels("en")["state." + s]),
    ["Ready", "Online", "Offline", "Paused", "Needs action"])
  assert.equal(labels("cs")["state.ready"], "Připraveno")
  // A contact reports only whether its receiver is connected to the server.
  for (const flags of [{team:true}, {remote:true}]) {
    for (const state of ["online", "offline"]) assert.equal(model.statusDetail({...flags, state}), "")
    assert.equal(model.statusDetail({...flags, state:"unknown"}), "unavailable")
  }
})

test("receiver details and untrusted states are unknown, never connected", () => {
  for (const state of [null, "<img src=x>", "constructor", "__proto__", "waiting", "connecting",
    "registered", "disabled", "replies_only", "desktop_blocked", "uncertain"]) {
    assert.equal(model.status({state}), "unknown")
    assert.equal(model.statusDetail({state}), "")
    assert.equal(model.connected({state}), false)
    assert.equal(model.activity({state, activity:"working"}), "")
  }
})

test("the next step from status is plain, bounded and shown for needs action", () => {
  const step = "Claude declined the prompt. Resume this Code session or reload the plugin."
  assert.equal(model.nextStep({local:true, state:"needs_action", next_step:step}), step)
  assert.equal(model.nextStep({state:"needs_action", next_step:"<b>x</b>\u202e\n"}), "bx/b")
  assert.equal(model.nextStep({state:"needs_action", next_step:"x".repeat(500)}).length, 400)
  for (const row of [{state:"ready"}, {state:"needs_action", next_step:["x"]},
    {team:true, state:"online", next_step:step}, {remote:true, state:"online", next_step:step}])
    assert.equal(model.nextStep(row), "")
  const view = read("AgentRow.qml")
  assert.match(view, /explanationText: blocked \? nextStep : reported \? reasonLabel : ""/)
  assert.match(view, /readonly property bool blocked: connection === "needs_action"/)
  assert.match(view, /item\.nextStep && !item\.blocked \? "\\n" \+ item\.nextStep/)
  assert.equal(model.visibility({visibility:"shared"}), "shared")
  assert.equal(model.visibility({visibility:"Shared"}), "")
})

test("activity and reasons are separate from transport and readiness", () => {
  const {activity, activityReason, status, statusDetail} = model
  for (const [signal, reason] of [["working", ""], ["idle", ""], ["waiting", "input"],
    ["waiting", "approval"], ["problem", "thread_unavailable"], ["problem", "model_error"],
    ["problem", "host_unavailable"], ["unknown", "not_loaded"]]) {
    const row = {local:true, state:"ready", activity:signal, activity_reason:reason}
    assert.equal(activity(row), signal)
    assert.equal(activityReason(row), reason)
    assert.equal(status(row), "ready")
    assert.equal(statusDetail(row), "ready")
    for (const lang of ["en", "cs"]) {
      const labels = JSON.parse(read("i18n/" + lang + ".json"))
      assert.ok(labels["activity." + signal])
      if (reason) assert.ok(labels["reason." + reason])
    }
  }
  for (const state of ["paused", "offline", "needs_action", "unknown"]) {
    const row = {local:true, state, activity:"problem", activity_reason:"thread_unavailable"}
    assert.equal(activity(row), "")
    assert.equal(activityReason(row), "")
    assert.equal(status(row), status({state}))
  }
})

test("sleeping keeps the connection, expires and gives way to idle without reconnecting", () => {
  const local = {agent:"alice/shop/code", local:true, pin:"p", state:"online"}
  const asleep = model.withActivity(local, {p:{activity:"sleeping", activity_reason:"not_loaded"}})
  assert.equal(model.status(asleep), "online")
  assert.equal(model.activityKey(asleep), "activity.sleeping")
  assert.equal(model.activityReason(asleep), "")
  assert.equal(model.activity(model.withActivity(asleep, {p:{activity:"idle"}})), "idle")
  for (const [lang, word] of [["en","Sleeping"], ["cs","Spí"]]) {
    const labels = JSON.parse(read("i18n/" + lang + ".json"))
    assert.equal(labels[model.activityKey(asleep)], word)
    assert.match(labels["activity.sleepingHint"], /Codex/)
  }
  for (const flags of [{team:true}, {remote:true}]) {
    const row = {...asleep, local:false, ...flags}
    assert.equal(model.activity({...row, state:"offline"}), "")
    assert.equal(model.activity(model.withActivity(row, {}, {[row.agent]:50}, 49)), "sleeping")
    assert.equal(model.activity(model.withActivity(row, {}, {[row.agent]:50}, 50)), "unknown")
  }
})

test("unknown activity never implies a free agent or a failed chat", () => {
  const row = {local:true, state:"online"}
  for (const signal of [undefined, null, "unknown", "constructor", "<img src=x>", {}, ["idle"]]) {
    const sample = {...row, activity:signal, activity_reason:"model_error"}
    assert.equal(model.activity(sample), "unknown")
    assert.equal(model.activityReason(sample), "")
    assert.equal(model.statusDetail(sample), "online")
  }
  for (const [activity, activity_reason] of [["problem", "approval"], ["working", "model_error"],
    ["waiting", "thread_unavailable"], ["idle", "input"], ["problem", "__proto__"], ["waiting", null]]) {
    assert.equal(model.activityReason({...row, activity, activity_reason}), "")
  }
  assert.equal(model.activityReason({...row, activity:"unknown", activity_reason:"host_unavailable"}), "signal_unavailable")
  for (const remote of [{team:true}, {remote:true}])
    assert.equal(model.activity({...remote, state:"online"}), "unknown")
})

test("live reports follow a local pairing pin, without changing rows or preserving stale reasons", () => {
  const row = Object.freeze({agent:"alice/shop/code", pin:"12345678", local:true, sender:true,
    state:"online", activity:"problem", activity_reason:"model_error"})
  const update = Object.freeze({[row.pin]:{activity:"working", state:"offline", sender:false, agent:"other/agent"}})
  for (const reports of [null, undefined, {}, {other:update[row.pin]}, {[row.pin]:null}])
    assert.equal(model.withActivity(row, reports), row)
  for (const invalid of [{...row, local:false}, {...row, pin:""}, {...row, pin:"constructor"}])
    assert.equal(model.withActivity(invalid, update), invalid)
  const next = model.withActivity(row, update)
  assert.equal(model.activity(next), "working")
  assert.equal(next.activity_reason, undefined)
  assert.equal(model.senderKey(next), model.senderKey(row))
  assert.equal(model.status(next), "online")
  assert.equal(model.activity(row), "problem")
  const busy = model.withActivity(row, {[row.pin]:{activity:"waiting", activity_reason:"approval"}})
  assert.equal(model.activityReason(busy), "approval")
  assert.match(read("AgentRow.qml"), /Model\.withActivity\(entry\.row, app\.activityByPin, app\.remoteUntil, app\.activityClock\)/)
})

test("ordinary contacts cannot address themselves or cross namespaces", () => {
  const sender = "alice/shop/code"
  const review = "alice/shop/review"
  const peer = "bob/shop/api"
  const contacts = model.allowed([sender, peer, review, "alice/test/qa", "alice/qa", "<img src=x>", "bob", null], sender)
  assert.deepEqual(Array.from(contacts), [peer, review])
  assert.equal(model.address("alice/default/code"), false)
  assert.equal(model.namespaceOf("alice/qa"), "default")
  assert.equal(model.senderKey({agent:sender, sender:true, pin:"x"}), "")
  assert.match(model.requestId(), /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
})

const local = agent => ({ agent, sender:true, local:true, pin:"a".repeat(64), state:"ready" })
const code = local("alice/shop/code")
const qa = local("alice/shop/qa")
const peer = "bob/shop/api"
const ref = row => model.senderKey(row)
const addresses = rows => Array.from(rows.filter(r => r.agent), r => r.agent)

test("shared activity decorates existing online contacts and never overrides a local pairing", () => {
  const source = Object.freeze({...code, activity:"working"})
  const mac = Object.freeze({agent:"alice/shop/mac", state:"online", local:false})
  const lab = "alice/lab/code"
  const absent = "unknown/shop/device"
  const routes = {[ref(source)]:[mac.agent, peer]}
  const presence = {[mac.agent]:"online", [peer]:"online", [lab]:"online", [absent]:"online"}
  const remote = {[ref(source)]:[lab]}
  const activities = {[source.agent]:"problem", [mac.agent]:"working", [peer]:"idle", [lab]:"waiting", [absent]:"idle"}
  const book = model.readDirectory({ok:true, agents:[source, mac], routes, presence, remote, activities})
  assert.equal(book.entries[source.agent].row, source)
  assert.equal(model.activity(source), "working")
  assert.equal(model.activity(book.entries[mac.agent].row), "working")
  assert.equal(model.activity(book.entries[peer].row), "idle")
  assert.equal(model.activity(book.entries[lab].row), "waiting")
  assert.equal("activity_reason" in book.entries[lab].row, false)
  assert.equal(book.entries[absent], undefined)
  assert.equal(mac.activity, undefined)
  assert.deepEqual([book.online, book.total, book.localOnline], [4, 4, 1])
  const old = model.directory([source, mac], routes, presence, remote)
  assert.deepEqual(Array.from(book.choices), Array.from(old.choices))
  assert.equal(model.activity(old.entries[mac.agent].row), "unknown")
})

test("contacts show their client and only own remote addresses their computer", () => {
  const lab = "alice/lab/code"
  const routes = {[ref(code)]:[peer]}
  const labels = {[peer]:{client:"claude", computer:"Bob's PC"}, [lab]:{client:"codex", computer:"Studio\u202e<Mac>"}}
  const book = model.readDirectory({ok:true, agents:[code], routes, presence:{[peer]:"online", [lab]:"offline"},
    remote:{[ref(code)]:[lab]}, labels})
  assert.equal(book.entries[peer].row.client, "claude")
  assert.equal("computer" in book.entries[peer].row, false)
  assert.equal(book.entries[lab].row.client, "codex")
  assert.equal(book.entries[lab].row.computer, "StudioMac")
  const odd = model.readDirectory({ok:true, agents:[code], routes, presence:{[peer]:"online"},
    labels:{[peer]:{client:"<b>"}}})
  assert.equal("client" in odd.entries[peer].row, false)
})

test("remote waiting is neutral and activity details stay local", () => {
  const sample = {state:"online", activity:"waiting", activity_reason:"approval"}
  const localKey = model.activityKey({...sample, local:true})
  for (const flags of [{local:false}, {remote:true}, {team:true}]) {
    const row = {...sample, ...flags}
    const remoteKey = model.activityKey(row)
    assert.equal(model.activityReason(row), "")
    assert.equal(model.activityReason({...row, activity:"problem", activity_reason:"model_error"}), "")
    for (const [lang, word] of [["en", "Waiting"], ["cs", "Čeká"]]) {
      const labels = JSON.parse(read("i18n/" + lang + ".json"))
      assert.equal(labels[remoteKey], word)
      assert.notEqual(labels[remoteKey], labels[localKey])
    }
  }
})

test("missing, stale or invalid shared activity falls back to transport only", () => {
  const lookup = (state, activities) => model.directory([code], {[ref(code)]:[peer]}, {[peer]:state},
    undefined, activities).entries[peer].row
  for (const state of ["offline", "unknown", undefined])
    assert.equal(model.activity(lookup(state, {[peer]:"working"})), "")
  for (const report of [null, {}, Object.create({[peer]:"idle"}), {[peer]:["problem"]},
    {[peer]:"unknown"}, {[peer]:"constructor"}, {[peer]:{activity:"idle"}}])
    assert.equal(model.activity(lookup("online", report)), "unknown")
  const prior = Object.freeze({agent:peer, local:false, state:"online", activity:"problem", activity_reason:"model_error"})
  const cleared = model.directory([prior]).entries[peer].row
  assert.equal(model.activity(cleared), "unknown")
  assert.equal(cleared.activity_reason, undefined)
  assert.equal(prior.activity, "problem")
})

test("the panel and tooltip share the directory while the tooltip also counts this computer", () => {
  const contacts = ["alice/shop/mac", "alice/shop/home", "alice/shop/test", "alice/shop/build"]
  const data = {
    ok: true, agents: [code, qa],
    routes: {[ref(code)]: [qa.agent, ...contacts], [ref(qa)]: [code.agent, ...contacts]},
    presence: Object.fromEntries(contacts.map(a => [a, "online"]))
  }
  const counts = book => [book.online, book.total, book.localOnline, book.localTotal]
  const first = model.readDirectory(data)
  assert.deepEqual(counts(first), [6, 6, 2, 2])
  assert.deepEqual([first.groups[0].online, first.groups[0].total], [6, 6])
  data.presence[contacts[0]] = "offline"
  assert.deepEqual(counts(model.readDirectory(data)), [5, 6, 2, 2])
  data.agents[1] = {...qa, state:"paused"}
  assert.deepEqual(counts(model.readDirectory(data)), [4, 6, 1, 2])
  assert.deepEqual(counts(model.readDirectory({...data, ok:false})), [0, 0, 0, 0])
})

test("a local receiver need not be a sender and a listed address need not be local", () => {
  const reply = {...qa, sender:false, state:"online", creation_type:"automatic"}
  const elsewhere = {agent:"alice/shop/mac", local:false, state:"online"}
  const target = "alice/lab/home"
  const book = model.readDirectory({
    ok:true, agents:[code, reply, elsewhere, code, null, {...qa, agent:"<img>"}],
    routes:{[ref(code)]:[elsewhere.agent, peer]}, remote:{[ref(code)]:[target]},
    presence:{[target]:"offline", [peer]:"unknown"}
  })
  assert.deepEqual([book.online, book.total, book.localOnline, book.localTotal], [3, 4, 2, 2])
  assert.deepEqual(Array.from(book.entries[target].sources), [code.agent])
  assert.deepEqual(Array.from(book.groups, g => [g.ns, g.online, g.total]), [["shop",3,3], ["lab",0,1]])
})

test("icons distinguish this computer, other addresses of the same owner and teammates", () => {
  const elsewhere = "alice/shop/mac"
  const remote = "alice/lab/home"
  const other = "alice2/shop/mac"
  const agents = [code, {...qa, sender:false, state:"offline"}, {agent:"alice/shop/listed", local:false}]
  const book = model.directory(agents, {[ref(code)]:[elsewhere, other, qa.agent]}, {}, {[ref(code)]:[remote]})
  const kind = address => model.agentKind(book.entries[address])
  assert.equal(kind(code.agent), "local")
  assert.equal(kind(qa.agent), "local")
  assert.equal(kind(elsewhere), "other")
  assert.equal(kind(remote), "other")
  assert.equal(kind("alice/shop/listed"), "other")
  assert.equal(kind(other), "team")
  const multi = model.directory([local(peer), code], {[ref(local(peer))]:[elsewhere], [ref(code)]:[elsewhere]})
  assert.equal(model.agentKind(multi.entries[elsewhere]), "other")
})

test("each namespace groups addresses by role, with automatic origins counted only once", () => {
  const mac = "alice/shop/mac"
  const reply = {...local("alice/shop/return"), creation_type:"automatic", state:"online", sender:false}
  const book = model.directory([reply, code, qa], {[ref(code)]:[peer, mac, qa.agent, reply.agent]},
    {[peer]:"online", [mac]:"offline"})
  const rows = model.listing(book.groups, "", {})
  assert.deepEqual(Array.from(rows.slice(1), r => r.header
    ? [r.ns, r.section, r.foldKey, r.total, r.collapsed] : r.agent), [
    ["shop", "local", "local/shop", 2, false], code.agent, qa.agent,
    ["shop", "other", "other/shop", 1, false], mac,
    ["shop", "team", "team/shop", 1, false], peer,
    ["shop", "automatic", "automatic/shop", 1, true]
  ])
  assert.deepEqual([rows[0].online, rows[0].total], [4, 5])
  assert.equal(model.agentKind(book.entries[reply.agent]), "local")
  const folded = {"local/shop":true, "other/shop":true, "automatic/shop":false}
  assert.deepEqual(addresses(model.listing(book.groups, "", folded)), [peer, reply.agent])
  assert.deepEqual(addresses(model.listing(book.groups, "", {...folded, "team/shop":true})), [reply.agent])
})

test("section folds are scoped to a namespace and search temporarily reveals offline teammates", () => {
  const dev = local("alice/constructor/code")
  const api = "bob/constructor/api"
  const web = "bob/constructor/web"
  const book = model.directory([code, dev], {[ref(code)]:[peer], [ref(dev)]:[api, web]},
    {[peer]:"online", [api]:"offline", [web]:"online"})
  const normal = model.listing(book.groups, "", {})
  assert.deepEqual(Array.from(normal.filter(r => r.section), r => r.foldKey),
    ["local/shop", "team/shop", "local/constructor", "team/constructor"])
  const folded = Object.freeze({"team/constructor":true, "local/shop":true})
  const before = model.listing(book.groups, "", folded)
  assert.deepEqual(addresses(before), [peer, dev.agent])
  const hidden = Object.freeze({...folded, shop:true, "team/shop":true})
  const matches = model.listing(book.groups, " BOB/api ", hidden)
  assert.deepEqual(addresses(matches), [peer, api])
  const headers = matches.filter(r => r.header)
  assert.ok(headers.every(r => r.collapsed === false))
  assert.deepEqual(Array.from(headers, r => r.section ? [r.foldKey, r.total] : [r.ns, r.online, r.total]),
    [["shop", 2, 2], ["team/shop", 1], ["constructor", 2, 3], ["team/constructor", 1]])
  assert.deepEqual(addresses(model.listing(book.groups, "", hidden)), [dev.agent])
  assert.deepEqual(addresses(model.listing(book.groups, "", {...folded, constructor:true})), [peer])
})

test("localized section names reveal all matching agents, including automatic senders", () => {
  const mac = "alice/shop/mac"
  const reply = {...qa, creation_type:"automatic"}
  const book = model.directory([code, reply], {[ref(code)]:[peer, mac]})
  const labels = {local:"Na tomto počítači", other:"Moje další zařízení", team:"Tým", automatic:"Automatičtí odesílatelé"}
  const search = q => addresses(model.listing(book.groups, q, {shop:true}, labels))
  assert.deepEqual(search("POČÍTAČ"), [code.agent])
  assert.deepEqual(search("další"), [mac])
  assert.deepEqual(search("tým"), [peer])
  assert.deepEqual(search("odesílatelé"), [reply.agent])
  assert.deepEqual(search("bob/api"), [peer])
})

test("the widget uses one directory even when closed and translates both tooltip counts", () => {
  const widget = read("BarWidget.qml")
  assert.match(widget, /statusJob\.start\(\["directory"\]\)/)
  assert.match(widget, /root\.book = Model\.readDirectory\(data\)/)
  assert.doesNotMatch(widget.split("function close() {")[1].split("\n  }")[0], /\bbook\s*=/)
  assert.match(widget, /property string ratio: formatRatio\(book\.online, book\.total\)/)
  assert.match(widget, /property string localRatio: formatRatio\(book\.localOnline, book\.localTotal\)/)
  assert.doesNotMatch(widget, /showCount|text: .*root\.loaded \? root\.ratio/)
  assert.match(widget, /^\s*text: root\.ratio$/m)
  assert.doesNotMatch(widget, /↻/)
  assert.match(widget, /Qt\.MiddleButton.*root\.refresh\(\).*root\.checkDelivery\(\)/)
  assert.match(widget, /strings\.t\("tooltip"\)\.arg\(.*root\.ratio.*\n\s*\.arg\(.*root\.localRatio/)
  for (const lang of ["en", "cs"]) {
    const {tooltip} = JSON.parse(read("i18n/" + lang + ".json"))
    assert.deepEqual(tooltip.match(/%\d/g).sort(), ["%1", "%2"])
  }
})

test("a local question check cannot start a directory refresh or a second notification", () => {
  const widget = read("BarWidget.qml")
  const queue = read("Questions.qml")
  const {defaults} = JSON.parse(read("manifest.json")).barWidget
  assert.equal(defaults.attentionSeconds, 10)
  assert.equal(defaults.refreshSeconds, 60)
  assert.match(widget, /visible: !root\.locked && !root\.updateRequired && questions\.count > 0/)
  assert.match(widget, /text: I18n\.formatNumber\(questions\.count\)/)
  assert.match(widget, /\|\| questions\.unavailable\)/)
  assert.ok(widget.indexOf("Questions {") < widget.indexOf("Directory {"))
  assert.match(widget, /questions\.lock\(\)/)
  assert.match(queue, /running: !queue\.app\.locked && queue\.period > 0/)
  assert.match(queue, /listJob\.start\(\["questions", showing \? "list" : "count"\]\)/)
  assert.match(queue, /openJob\.start\(\["questions", "open", id\]\)/)
  assert.match(queue, /if \(!queue\.showing \|\| epoch !== queue\.epoch\) return/)
  assert.match(queue, /queue\.manualId = questionId/)
  assert.doesNotMatch(queue, /notify-send|app\.refresh|"directory"|openUrlExternally|execDetached|"resolve"/i)
})

test("a Cloud contact appears beside collapsed automatic addresses and needs no pairing", () => {
  const target = "alice/lab/code"
  const reply = {agent:"alice/lab/code-1234567890", creation_type:"automatic", state:"online"}
  const agents = [code, qa, reply]
  const remote = {[ref(code)]:[target, target, reply.agent], [ref(qa)]:[target]}
  const book = model.directory(agents, {}, {[target]:"online"}, remote)
  assert.deepEqual(Array.from(book.choices), [target])
  assert.equal(book.entries[target].row.remote, true)
  assert.equal(book.entries[target].row.team, false)
  assert.equal(book.entries[target].row.state, "online")
  assert.deepEqual(Array.from(book.entries[target].sources), [code.agent, qa.agent])
  assert.equal(model.suggest(agents, book.entries[target].sources, ref(qa), ""), qa.agent)
  const rows = model.listing(book.groups, "", {}).filter(r => r.ns === "lab")
  assert.equal(rows.length, 4)
  assert.deepEqual([rows[0].online, rows[0].total], [2,2])
  assert.equal(rows[1].section, "other")
  assert.equal(rows[2].agent, target)
  assert.ok(rows[3].section === "automatic" && rows[3].collapsed)
  assert.deepEqual(addresses(model.listing(book.groups, target, {lab:true})), [target, reply.agent])
  const offline = model.directory([code], {}, {[target]:"offline"}, {[ref(code)]:[target]})
  assert.equal(model.listing(offline.groups, "", {}).at(-1).agent, target)
  assert.equal(model.directory(agents, {}, {[target]:"online"}).entries[target], undefined)
})

test("only explicit remote contacts for the same owner and exact source pin can cross workspaces", () => {
  const target = "alice/lab/code"
  const automatic = {...local("alice/tools/return"), creation_type:"automatic"}
  const unpaired = {...local("alice/test/api"), local:false}
  const remote = {
    [ref(code)]:[qa.agent, code.agent, "alice2/lab/code", "bob/code", "alice/default/code",
      "alice/lab/<img>", null, 2, "alice/code", ...Array(512).fill(null), "alice/ignored"],
    [ref({...code, pin:"b".repeat(64)})]:[target],
    [ref(automatic)]:[target],
    [ref(unpaired)]:[target]
  }
  const book = model.directory([code, qa, automatic, unpaired], {[ref(code)]:[target]}, {}, remote)
  assert.deepEqual(Array.from(book.choices), ["alice/code"])
  assert.equal(book.entries[target], undefined)
  assert.deepEqual(Array.from(book.entries["alice/code"].sources), [code.agent])
})

test("an ordinary verified route takes priority over a permitted remote sender in any order", () => {
  const target = "alice/lab/code"
  const direct = local("alice/lab/qa")
  for (const agents of [[code, direct], [direct, code]]) {
    const book = model.directory(agents, {[ref(direct)]:[target]}, {}, {[ref(code)]:[target]})
    assert.deepEqual(Array.from(book.entries[target].sources), [direct.agent])
    assert.equal(model.suggest(agents, book.entries[target].sources, ref(code), ""), direct.agent)
    assert.deepEqual(Array.from(book.choices), [target])
  }
})

test("delivery uses the full target only for another workspace and the same owner", () => {
  const mid = model.requestId()
  const args = ["delivery", ref(code), mid]
  for (const target of [qa.agent, peer, "bob/lab/code", null])
    assert.deepEqual(Array.from(model.deliveryArgs(ref(code), mid, target)), args)
  for (const target of ["alice/lab/code", "alice/code"])
    assert.deepEqual(Array.from(model.deliveryArgs(ref(code), mid, target)), [...args, target])
})

test("contacts count once per address, with local status preferred and no new routes from presence", () => {
  const other = local("alice/test/code")
  const stale = ref({...other, pin:"b".repeat(64)})
  const book = model.directory([code, qa, other], {
    [ref(code)]:[peer, peer, code.agent, qa.agent, other.agent],
    [ref(qa)]:[peer, code.agent],
    [stale]:["bob/test/api"]
  }, {[peer]:"online", [qa.agent]:"offline", "bob/test/api":"online", "bob/shop/secret":"online"})
  assert.deepEqual(Array.from(book.entries[peer].sources), [code.agent, qa.agent])
  assert.deepEqual(Array.from(book.entries[qa.agent].sources), [code.agent])
  assert.equal(book.entries[peer].agent, "bob/shop/api")
  assert.equal(model.status(book.entries[peer].row), "online")
  assert.equal(model.statusDetail(book.entries[peer].row), "")
  assert.equal(book.entries[qa.agent].row, qa)
  assert.deepEqual(addresses(model.listing(book.groups, "bob/api", {})), [peer])
  assert.equal(book.entries["bob/test/api"], undefined)
  assert.equal(book.entries["bob/shop/secret"], undefined)
  assert.deepEqual(Array.from(book.choices), [code.agent, qa.agent, peer])
  const group = book.groups[0]
  assert.deepEqual([group.online, group.total], [3, 3])
  assert.deepEqual([book.online, book.total], [4, 4])
  assert.equal(group.people.length, 3)
})

test("offline and unknown contacts stay selectable and a refresh clears old presence", () => {
  const routes = {[ref(code)]:[peer]}
  for (const [presence, expected] of [
    [{[peer]:"online"}, "online"],
    [{[peer]:"offline"}, "offline"],
    [undefined, "unknown"],
    [{}, "unknown"],
    [{[peer]:"replies_only"}, "unknown"],
    [{[peer]:"<img src=x>"}, "unknown"]
  ]) {
    const book = model.directory([code], routes, presence)
    const contact = book.entries[peer].row
    assert.equal(model.status(contact), expected)
    assert.equal(model.statusDetail(contact), expected === "unknown" ? "unavailable" : "")
    assert.deepEqual(Array.from(book.choices), [peer])
    const counts = [expected === "online" ? 2 : 1, expected === "unknown" ? 1 : 2]
    assert.deepEqual([book.online, book.total], counts)
    assert.deepEqual([book.groups[0].online, book.groups[0].total], counts)
    assert.equal(book.groups[0].senders, 1)
  }
})

test("unknown team status does not reduce the connected ratio on older servers", () => {
  const routes = {[ref(code)]:[qa.agent, peer, "bob/shop/ios", "bob/shop/web"]}
  const book = model.directory([code, qa], routes)
  assert.equal(book.groups[0].people.length, 5)
  assert.deepEqual([book.online, book.total], [2, 2])
  const header = model.listing(book.groups, "", {})[0]
  assert.deepEqual([header.online, header.total], [2, 2])
  const mixed = model.directory([code, qa], routes, {[peer]:"online", "bob/shop/ios":"offline"})
  assert.deepEqual([mixed.online, mixed.total], [3, 4])
})

test("last valid pairing then preferred ready sender, ties require a choice", () => {
  const list = [code, qa]
  const both = [code.agent, qa.agent]
  assert.equal(model.suggest(list, both, ref(qa), code.agent), qa.agent)
  assert.equal(model.suggest(list, both, "stale", code.agent), code.agent)
  assert.equal(model.suggest(list, both, "stale", ""), "")
  assert.equal(model.suggest(list, [qa.agent], ref(code), code.agent), qa.agent)
  assert.equal(model.suggest(list, [], ref(code), code.agent), "")
  for (const state of ["online", "offline", "paused", "needs_action"])
    assert.equal(model.suggest([{...code, state}, qa], both, "", code.agent), qa.agent)
})

test("search reveals collapsed groups and setup is offered only without a sender", () => {
  const agents = [{agent:"alice/cloud/test", state:"online"}, {agent:"alice/other", state:"offline"},
                  {...code, project:"Marketplace"}, {agent:"alice/constructor/qa", state:"online"}]
  const book = model.directory(agents, {})
  const rows = model.listing(book.groups, "", {shop:true})
  assert.equal(rows[0].ns, "shop")
  assert.equal(rows.some(r => r.agent === code.agent), false)
  assert.equal(rows.find(r => r.ns === "default").collapsed, true)
  assert.deepEqual(Array.from(rows.filter(r => r.connect), r => r.ns), ["cloud","constructor"])
  assert.deepEqual(addresses(model.listing(book.groups, " MARKET ", {shop:true})), [code.agent])
  assert.deepEqual(addresses(model.listing(book.groups, "default", {})), ["alice/other"])
  assert.equal(model.listing(book.groups, "missing", {}).length, 0)
})

test("the directory shows the full address even with a single owner and repeated names", () => {
  const agents = [local("alice/shop/code"), local("alice/lab/code")]
  const rows = model.listing(model.directory(agents, {}).groups, "code", {})
  assert.deepEqual(addresses(rows), ["alice/shop/code", "alice/lab/code"])
  assert.match(read("AgentRow.qml"), /^\s*text: item\.entry\.agent$/m)
})

test("only automatic origins fold by default, independently per namespace, and search reveals them", () => {
  const hidden = {agent:"alice/shop/renamed", creation_type:"automatic", state:"online"}
  const other = {agent:"alice/renamed", creation_type:"automatic", state:"online"}
  const named = {agent:"alice/shop/codex-0123456789", creation_type:"generated", state:"online"}
  const book = model.directory([hidden, named, {...code, creation_type:"manual"}, other], {[ref(code)]:[hidden.agent]})
  const rows = model.listing(book.groups, "", {})
  assert.deepEqual(addresses(rows), [code.agent, named.agent])
  assert.deepEqual([rows[0].online, rows[0].total], [3,3])
  const header = rows.find(r => r.section === "automatic")
  assert.equal(header.total, 1)
  const unfolded = {[header.foldKey]:false}
  const open = model.listing(book.groups, "", unfolded)
  assert.deepEqual(Array.from(open.find(r => r.agent === hidden.agent).sources), [code.agent])
  assert.equal(open.some(r => r.agent === other.agent), false)
  assert.equal(model.listing(book.groups, "", {...unfolded, shop:true}).some(r => r.agent), false)
  const folded = {shop:true}
  assert.equal(model.listing(book.groups, "renamed", folded).filter(r => r.agent).length, 2)
  assert.equal(model.listing(book.groups, "", folded).some(r => r.agent), false)
})

test("the panel lists a bounded set of valid hidden namespaces", () => {
  assert.equal(model.hiddenNames(undefined), "")
  assert.equal(model.hiddenNames([]), "")
  assert.equal(model.hiddenNames(["shop", "studio"]), "shop, studio")
  assert.equal(model.hiddenNames(["<img src=x>", null, "https://one.test", "default"]), "default")
  assert.equal(model.hiddenNames(["a", "b", "c", "d"]), "a, b, c, …")
})

test("untrusted text is plain and never enters a shared tooltip", () => {
  assert.equal(model.clean("<img src=x>\u202e"), "img src=x")
  assert.match(read("Plain.qml"), /textFormat: Text.PlainText/)
  assert.match(read("Composer.qml"), /textFormat: TextEdit.PlainText/)
  for (const file of ["ActivityBadge.qml","AgentRow.qml","Questions.qml","BarWidget.qml","Composer.qml","Directory.qml","Pairing.qml"])
    for (const line of read(file).split("\n").filter(l => l.includes("tooltipText:")))
      assert.doesNotMatch(line,/\.agent|\.project|\.question|\.message|\.recipient|\.lastTarget|\.sender\b/)
})

test("translation catalogs have identical keys", () => {
  const keys = lang => Object.keys(JSON.parse(read("i18n/" + lang + ".json"))).sort()
  assert.deepEqual(keys("en"), keys("cs"))
})

test("a refusal while the panel is closed keeps its localized reason", () => {
  const labels = JSON.parse(read("i18n/en.json"))
  for (const code of ["sender_unavailable", "quota", "read_only", "permission", "recipient",
                      "rejected", "check_failed", "receiver_upgrade", "version_check", "update_required"]) {
    const key = model.failedReceipt(code)
    assert.equal(key, "error." + code)
    assert.ok(labels[key])
  }
  for (const code of ["uncertain", "failed", "timeout", "<img>", "saved", null])
    assert.equal(model.failedReceipt(code), "uncertain")
  assert.match(read("BarWidget.qml"), /root\.receipt = Model\.failedReceipt\(data\.error\)/)
})

test("a client older than 3.0 leaves only the update prompt and stops every poll", () => {
  const widget = read("BarWidget.qml")
  const queue = read("Questions.qml")
  assert.equal(JSON.parse(read("i18n/en.json"))["error.update_required"], "Update SuproWire to 3.0.")
  assert.match(JSON.parse(read("i18n/cs.json"))["error.update_required"], /SuproWire.*3\.0/)
  assert.match(widget, /observing: opened && overview && !locked && !updateRequired/)
  assert.match(widget, /running: root\.observing && root\.period > 0\s+interval: 5000/)
  assert.match(widget, /if \(root\.updateRequired\) return strings\.t\("error\.update_required"\)\s+if \(!root\.loaded\)/)
  assert.match(widget, /id: directory\s+visible: root\.overview && !root\.updateRequired/)
  assert.match(widget, /visible: root\.overview && root\.receipt !== "" && !root\.updateRequired/)
  assert.match(widget, /visible: root\.overview && root\.loaded && !root\.problem && !root\.updateRequired/)
  assert.match(widget, /tooltipText: root\.updateRequired \? "SuproWire\\n" \+ strings\.t\("error\.update_required"\)/)
  assert.match(widget, /root\.checks < 15 && !root\.updateRequired/)
  assert.match(widget, /active: !root\.locked && \(root\.updateRequired \|\|/)
  assert.match(queue, /showing: app\.opened && app\.overview && !app\.locked && !app\.updateRequired/)
  assert.match(queue, /running: !queue\.app\.locked && queue\.period > 0 && !queue\.app\.updateRequired/)
  // Every request reports an older client in the same way, and only a success clears it.
  assert.match(widget, /if \(data\.error === "update_required"\) updateRequired = true\s+else if \(data\.ok\) updateRequired = false/)
  assert.equal(widget.match(/root\.noticeClient\(data\)/g).length, 4)
  assert.equal(queue.match(/queue\.app\.noticeClient\(data\)/g).length, 2)
  assert.doesNotMatch(widget + queue, /activityUnsupported|activity_unsupported|Attention/)
})

test("the pairing guide connects a chat in a named workspace", () => {
  assert.equal(model.setupCommand("shop"), "suprowire connect --workspace shop")
  assert.equal(model.setupCommand("default"), "suprowire connect --workspace default")
  for (const ns of ["", "Shop", "shop; rm -rf", "-w", "a".repeat(33), null, undefined])
    assert.equal(model.setupCommand(ns), "")
  const guide = read("Pairing.qml")
  assert.match(guide, /text: Model\.setupCommand\(guide\.app\.pairing\)/)
  assert.doesNotMatch(guide, /--namespace/)
})

test("visible texts use the 3.0 vocabulary", () => {
  for (const lang of ["en", "cs"]) {
    const text = Object.values(JSON.parse(read("i18n/" + lang + ".json"))).join("\n")
    assert.doesNotMatch(text, /namespace|attention|decision|device|zařízení|rozhodnutí/i)
  }
  const en = JSON.parse(read("i18n/en.json"))
  const cs = JSON.parse(read("i18n/cs.json"))
  assert.deepEqual([en["visibility.shared"], en["visibility.private"]], ["Shared", "Private"])
  assert.deepEqual([cs["visibility.shared"], cs["visibility.private"]], ["Sdílená", "Soukromá"])
  assert.match(en.pending, /^Questions · %1$/)
  assert.match(cs.pending, /^Otázky · %1$/)
  assert.match(en.pair, /setup prompt/)
  assert.match(en.setupIntro, /workspace/)
  assert.match(en["group.other"], /computers/)
})

test("remote activity expires while the directory remains open, even on a manual refresh schedule", () => {
  const row = { agent: "bob/shop/api", team: true, state:"online", activity:"working" }
  const until = model.deadlines({ [row.agent]: 3000, invalid: 50, "bob/shop/qa": 46000 }, 1000)
  assert.deepEqual(Object.keys(until), [row.agent])
  assert.equal(model.withActivity(row, {}, until, 3999).activity, "working")
  for (const now of [4000, 90000, -50000]) {
    const result = model.withActivity(row, {}, until, now)
    assert.equal(result.activity, "unknown")
    assert.equal(result.state, "online")
  }
  assert.equal(model.withActivity(row, {}, {}, 2000).activity, "unknown")
})
