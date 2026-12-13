import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui
import "Model.js" as Model

Ui.BarWidget {
  id: root
  moduleName: "supronivelo.suprowire"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  property bool opened: false
  property bool composing: false
  property bool snipping: false
  property bool openPicker: false
  property bool loaded: false
  property bool unavailable: false
  property string problem: ""
  property string contactsError: ""
  property string sender: ""
  property string recipient: ""
  property var agents: []
  property var contacts: []
  property string loadedFor: ""
  property string receipt: ""
  property string lastTarget: ""
  property string lastId: ""
  property string lastFrom: ""
  property int checks: 0

  readonly property color ink: Commons.Color.popups.text
  readonly property color muted: Qt.alpha(ink, 0.77)
  readonly property color accent: Commons.Color.accent
  // Use darker variants of the two speech bubbles on light panels.
  readonly property bool lightPanel: Util.luminance(Commons.Color.popups.background) > 0.3
  readonly property color wireBlue: lightPanel ? "#265cfa" : "#709bff"
  readonly property color wireMint: lightPanel ? "#00765f" : "#5deec6"
  readonly property var senders: agents.filter(function(a) { return Model.senderKey(a) !== "" })
  readonly property var senderRow: Model.find(senders, sender)
  readonly property string senderRef: Model.senderKey(senderRow)
  readonly property var choices: loadedFor && loadedFor === senderRef ? Model.destinations(agents, contacts, sender) : []
  readonly property int online: agents.filter(Model.connected).length
  readonly property string ratio: I18n.formatNumber(online) + "/" + I18n.formatNumber(agents.length)
  readonly property int period: Math.max(0, Math.min(3600, Number(setting("refreshSeconds", 60)) || 0))
  readonly property bool locked: !!bar && bar.sessionLocked === true
  readonly property bool busy: sendJob.running || grab.running || snipping
  readonly property bool canSend: composing && opened && !locked && !busy && senderRef !== ""
    && choices.indexOf(recipient) >= 0 && (editor.message.trim().length > 0 || editor.token !== "")
    && editor.message.length <= 16000
  readonly property var recipientRow: Model.find(agents, recipient)
  readonly property var listing: {
    const list = agents.slice()
    for (const address of choices)
      if (!Model.find(agents, address)) list.push({agent:address, team:true})
    return list
  }

  function open() {
    if (locked || opened) return
    opened = true
    if (!composing) refresh()
    loadContacts()
  }

  function close() {
    opened = false
    if (!sendJob.running) clearDraft()
  }

  function toggle() { if (opened) close(); else open() }

  function compose() {
    open()
    if (opened && !composing && !sendJob.running) begin("")
  }

  function begin(target) {
    if (busy) return
    if (target && choices.indexOf(target) < 0) return
    recipient = target
    composing = true
    openPicker = !target && !choices.length
    Qt.callLater(function() {
      if (root.opened && root.composing) editor.focusEditor()
    })
  }

  function clearDraft() {
    openPicker = false
    composing = false
    recipient = ""
    editor.clear()
    chooser.close()
  }

  function back() {
    if (sendJob.running) return
    if (!composing) { close(); return }
    clearDraft()
    focusBox.forceActiveFocus()
    refresh()
  }

  function refresh() {
    if (!locked && !composing && !statusJob.running) statusJob.start(["status"])
  }

  function loadContacts() {
    if (!opened || !senderRef || contactJob.running || senderRef === loadedFor) return
    contactsError = ""
    contactJob.forSender = senderRef
    contactJob.start(["contacts", senderRef])
  }

  function chooseSender(address) {
    if (busy || address === sender || !Model.find(senders, address)) return
    recipient = ""
    sender = address
    loadedFor = ""
    contacts = []
    loadContacts()
  }

  function send() {
    if (!canSend) return
    const text = editor.message.trim() ? editor.message : ""
    const key = editor.keyFor(senderRef, recipient, text)
    const args = ["send", senderRef, recipient, key]
    if (editor.token) args.push(editor.token)
    editor.errorCode = ""
    sendJob.forSender = senderRef
    sendJob.targetAddress = recipient
    sendJob.start(args, text)
  }

  function capture(kind) {
    if (busy || !composing || !opened) return
    editor.errorCode = ""
    grab.kind = kind
    grab.serial = editor.serial
    if (kind === "region") {
      snipping = true
      settle.restart()
    } else grab.start([kind])
  }

  function discard(token) {
    if (/^[0-9a-f]{32}$/.test(token))
      Quickshell.execDetached(["python3", "-B", decodeURIComponent(String(Qt.resolvedUrl("capture.py")).slice(7)), "discard", token])
  }

  function checkDelivery() {
    if (!lastId || delivery.running || locked) return
    delivery.mid = lastId
    delivery.start(["delivery", lastFrom, lastId])
  }

  Component.onCompleted: Qt.callLater(function(){ if (root.period > 0) root.refresh() })
  onLockedChanged: if (locked) close()
  onOpenedChanged: if (!opened) { loadedFor = ""; contacts = []; contactsError = "" }
  Timer {
    running: root.period > 0 && !root.locked && !root.composing
    repeat: true
    interval: Math.max(15, root.period) * 1000
    onTriggered: root.refresh()
  }
  Timer {
    id: settle
    interval: 220
    onTriggered: {
      if (root.opened && root.snipping) grab.start(["region"])
      else root.snipping = false
    }
  }
  Timer {
    id: receiptTimer
    interval: 4000
    running: root.opened && !root.composing && !delivery.running && !!root.lastId
      && root.receipt !== "replied" && root.checks < 15
    repeat: true
    onTriggered: { root.checks++; root.checkDelivery() }
  }

  Request {
    id: statusJob
    onResult: function(data) {
      // Do not change the sender underneath a draft, even if a refresh finishes late.
      if (root.composing && root.loaded && root.senderRef) return
      root.loaded = true
      root.problem = data.ok ? "" : data.error
      root.unavailable = data.unavailable > 0
      root.agents = data.ok && Array.isArray(data.agents)
        ? data.agents.filter(function(row){return row && Model.address(row.agent)}) : []
      if (!root.senderRow) {
        const preferred = Model.find(root.senders, root.setting("defaultSender", ""))
        const first = preferred || root.senders.find(Model.ready) || root.senders[0]
        root.sender = first ? first.agent : ""
      }
      root.loadedFor = ""
      root.loadContacts()
    }
  }

  Request {
    id: contactJob
    property string forSender
    onResult: function(data) {
      if (!root.opened) return
      if (forSender !== root.senderRef) { Qt.callLater(root.loadContacts); return }
      root.contactsError = data.ok ? "" : (data.error || "failed")
      root.contacts = data.ok ? Model.allowed(data.contacts, root.sender) : []
      root.loadedFor = forSender
      if (root.openPicker && root.composing && !root.recipient && !editor.message && !root.busy && !chooser.popupOpen) {
        root.openPicker = false
        Qt.callLater(function() {
          if (root.opened && root.composing && !root.recipient && !editor.message) editor.focusEditor()
        })
      }
    }
  }

  Request {
    id: grab
    program: "capture.py"
    property string kind
    property int serial
    onResult: function(data) {
      root.snipping = false
      if (!root.opened || !root.composing || serial !== editor.serial || root.locked) {
        if (data.token) root.discard(data.token)
        return
      }
      editor.receive(kind, data)
    }
  }

  Request {
    id: sendJob
    property string forSender
    property string targetAddress
    onResult: function(data) {
      if (data.ok && /^[a-f0-9-]{36}$/.test(data.id)) {
        root.lastTarget = targetAddress
        root.lastFrom = forSender
        root.lastId = data.id
        root.receipt = "saved"
        root.checks = 0
        root.clearDraft()
        if (root.opened) focusBox.forceActiveFocus()
      } else {
        editor.errorCode = data.error || "uncertain"
        if (!root.opened) {
          root.lastId = ""
          root.lastTarget = targetAddress
          root.receipt = "uncertain"
          root.clearDraft()
        }
      }
    }
  }

  Request {
    id: delivery
    property string mid
    onResult: function(data) {
      const stages = ["saved","delivered","read","replied"]
      if (data.ok && mid === root.lastId && stages.indexOf(data.stage) > stages.indexOf(root.receipt))
        root.receipt = data.stage
    }
  }

  ShellIpc {
    target: "supronivelo.suprowire"
    function open(): void { root.open() }
    function close(): void { root.close() }
    function toggle(): void { root.toggle() }
    function compose(): void { root.compose() }
    function refresh(): void { root.refresh() }
  }

  Ui.WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    active: !!root.problem || root.unavailable || root.receipt === "uncertain"
    labelVisible: false
    hasVisualContent: true
    fixedWidth: root.vertical ? -1 : Math.max(Style.bar.iconSlot, markRow.implicitWidth + Style.space(10))
    fixedHeight: root.vertical ? Style.bar.iconSlot : -1
    tooltipText: strings.t("tooltip").arg(root.loaded && !root.problem ? root.ratio : "—")

    Row {
      id: markRow
      anchors.centerIn: parent
      spacing: Style.space(5)
      scale: button.pressScale
      WireMark {
        size: Math.max(1, Math.min(root.barSize - Style.space(4), Style.space(22)))
        anchors.verticalCenter: parent.verticalCenter
        Rectangle {
          visible: button.active && !countLabel.visible
          anchors.right: parent.right
          anchors.bottom: parent.bottom
          width: Style.space(7)
          height: width
          radius: width / 2
          color: button.activeColor
        }
      }
      Plain {
        id: countLabel
        visible: !root.vertical && root.setting("showCount", true)
        anchors.verticalCenter: parent.verticalCenter
        text: root.problem ? "!" : root.loaded ? root.ratio : "…"
        color: button.active ? button.activeColor : button.foreground
        font.family: button.fontFamily
        font.pixelSize: button.fontSize
        renderType: Text.NativeRendering
      }
    }
    onPressed: function(b) {
      if (b === Qt.RightButton) root.compose()
      else if (b === Qt.MiddleButton) root.refresh()
      else root.toggle()
    }
  }

  Ui.KeyboardPanel {
    id: panel
    anchorItem: button
    bar: root.bar
    owner: root
    open: root.opened && !root.snipping
    focusTarget: root.composing ? editor.focusItem : focusBox
    contentWidth: panel.fittedContentWidth(Style.space(405))
    contentHeight: panel.fittedContentHeight(stack.implicitHeight)

    Item {
      id: focusBox
      anchors.fill: parent
      Keys.onEscapePressed: root.back()
      Keys.onPressed: function(event) {
        if (root.composing) {
          if ((event.key === Qt.Key_Enter || event.key === Qt.Key_Return) && (event.modifiers & Qt.ControlModifier)) {
            event.accepted = true
            root.send()
          }
          return
        }
        if (event.key === Qt.Key_Down || event.key === Qt.Key_Up) {
          const down = event.key === Qt.Key_Down
          let i = people.currentIndex < 0 ? people.count : people.currentIndex
          do { i = (i + (down ? 1 : -1) + people.count + 1) % (people.count + 1) }
          while (i !== people.count && root.choices.indexOf(root.listing[i].agent) < 0)
          people.currentIndex = i === people.count ? -1 : i
          event.accepted = true
        } else if (event.key === Qt.Key_Enter || event.key === Qt.Key_Return) {
          root.begin(people.currentIndex < 0 ? "" : root.listing[people.currentIndex].agent)
          event.accepted = true
        }
      }

      Flickable {
        id: viewport
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: stack.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        Controls.ScrollBar.vertical: Controls.ScrollBar { policy: Controls.ScrollBar.AsNeeded }

        Column {
          id: stack
          width: viewport.width
          spacing: Style.space(10)

          RowLayout {
            width: parent.width
            spacing: Style.space(6)
            Action {
              visible: root.composing
              text: "←"
              enabled: !root.busy
              tooltipText: strings.t("back")
              onClicked: root.back()
            }
            WireMark {
              size: Style.space(32)
              Layout.preferredWidth: size
              Layout.preferredHeight: size
              Layout.rightMargin: Style.space(3)
            }
            ColumnLayout {
              Layout.fillWidth: true
              spacing: 0
              Plain {
                Layout.fillWidth: true
                text: "SuproWire"
                font.pixelSize: Style.font.heading
                font.bold: true
              }
              Plain {
                visible: root.composing
                Layout.fillWidth: true
                text: strings.t("sendTo")
                color: root.muted
                font.pixelSize: Style.font.bodySmall
              }
            }
            Plain {
              visible: !root.composing && root.loaded && !root.problem
              color: root.muted
              text: root.ratio
            }
            Action {
              visible: !root.composing
              text: "↻"
              tooltipText: strings.t("refresh")
              enabled: !statusJob.running && !contactJob.running
              onClicked: { root.refresh(); root.checkDelivery() }
            }
            Action { text: "×"; tooltipText: strings.t("close"); onClicked: root.close() }
          }

          Plain {
            width: parent.width
            visible: text !== ""
            wrapMode: Text.Wrap
            color: root.problem || root.contactsError ? Commons.Color.urgent : root.muted
            text: !root.loaded ? strings.t("loading")
              : root.problem ? strings.t("error." + root.problem, strings.t("error.failed"))
              : !root.senders.length ? strings.t("pair")
              : root.contactsError ? strings.t("contactsError")
              : root.unavailable ? strings.t("partial") : ""
          }

          Ui.Dropdown {
            id: chooser
            visible: root.senders.length > 0
            width: parent.width
            enabled: !root.busy
            label: strings.t("from")
            options: root.senders.map(function(row){return row.agent})
            value: root.sender
            onChanged: function(value) { root.chooseSender(value) }
          }

          Action {
            width: parent.width
            visible: !root.composing
            selected: true
            foreground: root.accent
            text: strings.t("sendTo")
            iconText: "󰒊"
            enabled: root.senders.length > 0
            onClicked: root.begin("")
          }

          RowLayout {
            visible: !root.composing && root.receipt !== ""
            width: parent.width
            Plain {
              Layout.fillWidth: true
              text: root.receipt ? strings.t("receipt." + root.receipt).arg(root.lastTarget) : ""
              wrapMode: Text.WrapAnywhere
              color: root.receipt === "uncertain" ? Commons.Color.warning
                : root.receipt === "read" || root.receipt === "replied" ? root.wireMint : root.wireBlue
            }
            Action {
              text: "×"
              tooltipText: strings.t("dismiss")
              onClicked: { root.receipt = ""; root.lastId = "" }
            }
          }

          ListView {
            id: people
            visible: !root.composing && count > 0
            width: parent.width
            height: Math.min(contentHeight, Style.space(375), Math.max(Style.space(125), panel.availableCardHeight - Style.space(185)))
            model: root.listing
            clip: true
            currentIndex: -1
            boundsBehavior: Flickable.StopAtBounds
            Controls.ScrollBar.vertical: Controls.ScrollBar {}
            delegate: AgentRow {
              required property int index
              required property var modelData
              row: modelData
              strings: stringsRef
              readyColor: root.wireMint
              connectedColor: root.wireBlue
              width: ListView.view.width
              canPick: root.choices.indexOf(modelData.agent) >= 0
              highlighted: people.currentIndex === index
              isSender: root.sender === modelData.agent
              first: index === 0 || index === root.agents.length
              onPicked: root.begin(modelData.agent)
            }
          }

          Composer {
            id: editor
            visible: root.composing
            width: parent.width
            app: root
            strings: stringsRef
          }
        }
      }
    }
  }

  readonly property var stringsRef: strings
  onComposingChanged: {
    viewport.contentY = 0
    people.currentIndex = -1
  }
}
