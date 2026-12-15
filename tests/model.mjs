import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import test from "node:test"
import vm from "node:vm"

const read = file => readFileSync(new URL("../" + file, import.meta.url), "utf8")
const model = vm.createContext({})
vm.runInContext(read("Model.js"), model)

test("online includes verified, unverified and replies-only connections", () => {
  for (const route of ["queue_ready", "desktop_ready"]) {
    const row = {local:true, state:"online", route}
    assert.equal(model.status(row), "online")
    assert.equal(model.statusDetail(row), "ready")
    assert.equal(model.status({state:"paused", route}), "paused")
  }
  for (const route of ["monitor_unverified", "queue_unverified", "unverified"]) {
    const row = {local:true, state:"online", route}
    assert.equal(model.status(row), "online")
    assert.equal(model.statusDetail(row), "unverified")
  }
  const blocked = {local:true, state:"online", route:"desktop_blocked"}
  assert.equal(model.status(blocked), "online")
  assert.equal(model.statusDetail(blocked), "desktop_blocked")
  assert.match(read("AgentRow.qml"), /visible: item\.diagnostic === "desktop_blocked"/)
  assert.equal(model.statusDetail({local:false, state:"online"}), "")
  assert.equal(model.status({state:"replies_only"}), "online")
  assert.equal(model.statusDetail({state:"replies_only"}), "replies_only")
  assert.equal(model.connected({state:"replies_only"}), true)
})

test("simplified labels retain diagnostic details and never echo untrusted state", () => {
  for (const state of ["off", "disabled", "registered", "missing_codex", "codex_unavailable", "offline"]) {
    assert.equal(model.status({state}), "offline")
    assert.equal(model.statusDetail({state}), state === "offline" ? "" : state)
  }
  for (const state of ["connecting", "reconnecting", "waiting"]) {
    assert.equal(model.status({state}), "connecting")
    assert.equal(model.statusDetail({state}), state === "connecting" ? "" : state)
  }
  assert.equal(model.status({state:"uncertain"}), "unknown")
  assert.equal(model.statusDetail({state:"uncertain"}), "uncertain")
  for (const state of [null, "<img src=x>", "constructor", "__proto__"]) {
    assert.equal(model.status({state}), "unknown")
    assert.equal(model.statusDetail({state}), "")
  }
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

const local = agent => ({ agent, sender:true, local:true, pin:"a".repeat(64), state:"online", route:"queue_ready" })
const code = local("alice/shop/code")
const qa = local("alice/shop/qa")
const peer = "bob/shop/api"
const ref = row => model.senderKey(row)

test("a Cloud contact appears beside collapsed automatic addresses and needs no pairing", () => {
  const target = "alice/lab/code"
  const reply = {agent:"alice/lab/code-1234567890", creation_type:"automatic", state:"replies_only"}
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
  assert.equal(rows.length, 3)
  assert.deepEqual([rows[0].online, rows[0].total], [2,2])
  assert.equal(rows[1].agent, target)
  assert.ok(rows[2].automatic && rows[2].collapsed)
  assert.equal(model.listing(book.groups, target, {lab:true})[1].agent, target)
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
  assert.equal(model.listing(book.groups, "bob/api", {})[1].agent, peer)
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
  const waiting = {...code, state:"waiting"}
  assert.equal(model.suggest([waiting, qa], both, "", code.agent), qa.agent)
  const unverified = {...code, route:"unverified"}
  assert.equal(model.suggest([unverified, qa], both, "", code.agent), qa.agent)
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
  assert.equal(model.listing(book.groups, " MARKET ", {shop:true})[1].agent, code.agent)
  assert.equal(model.listing(book.groups, "default", {})[1].agent, "alice/other")
  assert.equal(model.listing(book.groups, "missing", {}).length, 0)
})

test("the directory shows the full address even with a single owner and repeated names", () => {
  const agents = [local("alice/shop/code"), local("alice/lab/code")]
  const rows = model.listing(model.directory(agents, {}).groups, "code", {})
  assert.deepEqual(Array.from(rows.filter(r => r.agent), r => r.agent), ["alice/shop/code", "alice/lab/code"])
  assert.match(read("AgentRow.qml"), /^\s*text: item\.entry\.agent$/m)
})

test("only automatic origins fold, independently per namespace, and search reveals them", () => {
  const hidden = {agent:"alice/shop/renamed", creation_type:"automatic", state:"online"}
  const other = {agent:"alice/renamed", creation_type:"automatic", state:"replies_only"}
  const named = {agent:"alice/shop/codex-0123456789", creation_type:"generated", state:"replies_only"}
  const book = model.directory([hidden, named, {...code, creation_type:"manual"}, other], {[ref(code)]:[hidden.agent]})
  const rows = model.listing(book.groups, "", {})
  assert.deepEqual(Array.from(rows.filter(r => r.agent), r => r.agent), [named.agent, code.agent])
  assert.deepEqual([rows[0].online, rows[0].total], [3,3])
  const header = rows.find(r => r.automatic)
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
  for (const file of ["AgentRow.qml","BarWidget.qml","Composer.qml","Directory.qml","Pairing.qml"])
    for (const line of read(file).split("\n").filter(l => l.includes("tooltipText:")))
      assert.doesNotMatch(line,/\.agent|\.project|\.message|\.recipient|\.lastTarget|\.sender\b/)
})

test("translation catalogs have identical keys", () => {
  const keys = lang => Object.keys(JSON.parse(read("i18n/" + lang + ".json"))).sort()
  assert.deepEqual(keys("en"), keys("cs"))
})

test("a refusal while the panel is closed keeps its localized reason", () => {
  const labels = JSON.parse(read("i18n/en.json"))
  for (const code of ["sender_unavailable", "quota", "read_only", "permission", "recipient",
                      "rejected", "check_failed", "version_check", "version_required"]) {
    const key = model.failedReceipt(code)
    assert.equal(key, "error." + code)
    assert.ok(labels[key])
  }
  for (const code of ["uncertain", "failed", "timeout", "<img>", "saved", null])
    assert.equal(model.failedReceipt(code), "uncertain")
  assert.match(read("BarWidget.qml"), /root\.receipt = Model\.failedReceipt\(data\.error\)/)
})
