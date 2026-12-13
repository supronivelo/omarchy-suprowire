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

test("only contacts of the selected sender can be addressed", () => {
  const sender = "alice/shop/code"
  const review = "alice/shop/review"
  const peer = "bob/shop/api"
  const contacts = model.allowed([sender, peer, review, "<img src=x>", "bob", null], sender)
  const rows = [sender, review, "alice/test/qa"].map(agent => ({agent}))
  assert.deepEqual(Array.from(model.destinations(rows, contacts, sender)), [review, peer])
  assert.equal(model.senderKey({agent:sender, sender:true, pin:"x"}), "")
  assert.match(model.requestId(), /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
})

test("untrusted text is plain and never enters a shared tooltip", () => {
  assert.equal(model.clean("<img src=x>\u202e"), "img src=x")
  assert.match(read("Plain.qml"), /textFormat: Text.PlainText/)
  assert.match(read("Composer.qml"), /textFormat: TextEdit.PlainText/)
  for (const file of ["AgentRow.qml","BarWidget.qml","Composer.qml"])
    for (const line of read(file).split("\n").filter(l => l.includes("tooltipText:")))
      assert.doesNotMatch(line,/\.agent|\.project|\.message|\.recipient|\.lastTarget|\.sender\b/)
})

test("translation catalogs have identical keys", () => {
  const keys = lang => Object.keys(JSON.parse(read("i18n/" + lang + ".json"))).sort()
  assert.deepEqual(keys("en"), keys("cs"))
})
