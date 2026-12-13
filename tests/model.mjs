import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import test from "node:test"
import vm from "node:vm"

const read = file => readFileSync(new URL("../" + file, import.meta.url), "utf8")
const model = vm.createContext({})
vm.runInContext(read("Model.js"), model)

test("only verified local routes appear ready", () => {
  for (const route of ["queue_ready", "desktop_ready"]) {
    assert.equal(model.status({state:"online", route}), "ready")
    assert.equal(model.status({state:"paused", route}), "paused")
  }
  assert.equal(model.status({state:"online", route:"monitor_unverified"}), "online")
  assert.equal(model.status({state:"<img src=x>"}), "unknown")
  assert.equal(model.connected({state:"replies_only"}), true)
})

test("senders cannot address themselves or cross namespaces", () => {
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

test("one team row combines verified routes and does not inflate agent counts", () => {
  const other = local("alice/test/code")
  const stale = ref({...other, pin:"b".repeat(64)})
  const book = model.directory([code, qa, other], {
    [ref(code)]:[peer, peer, code.agent, qa.agent, other.agent],
    [ref(qa)]:[peer, code.agent],
    [stale]:["bob/test/api"]
  })
  assert.deepEqual(Array.from(book.entries[peer].sources), [code.agent, qa.agent])
  assert.deepEqual(Array.from(book.entries[qa.agent].sources), [code.agent])
  assert.equal(book.entries[peer].agent, "bob/shop/api")
  assert.equal(model.listing(book.groups, "bob/api", {})[1].agent, peer)
  assert.equal(book.entries["bob/test/api"], undefined)
  assert.deepEqual(Array.from(book.choices), [code.agent, qa.agent, peer])
  const group = book.groups[0]
  assert.equal(group.online, 2)
  assert.equal(group.total, 2)
  assert.equal(group.people.length, 3)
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
