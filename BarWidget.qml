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
  property string pairing: ""
  readonly property bool overview: !composing && !pairing
  readonly property bool loading: statusJob.running && opened && overview
  property int session: 0
  property bool loaded: false
  property bool unavailable: false
  property string hiddenNamespaces: ""
  property string problem: ""
  property string sender: ""
  property string recipient: ""
  property var book: Model.directory([])
  property var activityByPin: ({})
  property var remoteUntil: ({})
  property double activityClock: 0
  property int activitySession: 0
  // An older client than 3.0 only answers --version. The panel then shows the update prompt alone.
  property bool updateRequired: false
  readonly property bool observing: opened && overview && !locked && !updateRequired

  function noticeClient(data) {
    if (data.error === "update_required") updateRequired = true
    else if (data.ok) updateRequired = false
  }

  onObservingChanged: {
    activitySession++
    activityClock = Date.now()
    activityByPin = ({})
    if (observing) Qt.callLater(refreshActivity)
  }

  function refreshActivity() {
    if (!observing || activityJob.running) return
    activityJob.session = activitySession
    activityJob.start(["activity"])
  }

  // Local reads use one daemon connection for all chats. They never fetch
  // contacts or change the list model, selection, sender pin or scroll offset.
  Timer {
    running: root.observing && root.period > 0
    interval: 5000
    repeat: true
    onTriggered: root.refreshActivity()
  }
  Timer {
    id: forgetLocal
    interval: 10000
    onTriggered: root.activityByPin = ({})
  }
  Timer {
    running: root.observing && Object.keys(root.remoteUntil).length > 0
    interval: 1000
    repeat: true
    onTriggered: root.activityClock = Date.now()
  }
  Request {
    id: activityJob
    property int session
    onResult: function(data) {
      root.noticeClient(data)
      if (!root.observing) return
      if (session !== root.activitySession) {
        Qt.callLater(root.refreshActivity)
        return
      }
      root.activityByPin = data.ok && data.activity ? data.activity : ({})
      forgetLocal.restart()
    }
  }
  property var remembered: ({})
  property string receipt: ""
  readonly property bool receiptError: receipt.startsWith("error.")
  readonly property bool receiptWarning: receiptError || receipt === "uncertain"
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
  readonly property var agents: book.agents
  readonly property var choices: book.choices
  readonly property var sources: book.entries[recipient] ? book.entries[recipient].sources : []
  readonly property string senderRef: sources.indexOf(sender) >= 0 ? Model.senderKey(Model.find(agents, sender)) : ""
  readonly property string ratio: formatRatio(book.online, book.total)
  readonly property string localRatio: formatRatio(book.localOnline, book.localTotal)
  readonly property int period: Math.max(0, Math.min(3600, Number(setting("refreshSeconds", 60)) || 0))
  readonly property bool locked: !!bar && bar.sessionLocked === true
  readonly property bool busy: sendJob.running || grab.running || snipping
  readonly property bool canSend: composing && opened && !locked && !busy && senderRef !== ""
    && choices.indexOf(recipient) >= 0 && (editor.message.trim().length > 0 || editor.token !== "")
    && editor.message.length <= 16000
  readonly property var recipientRow: book.entries[recipient] ? book.entries[recipient].row : null

  function formatRatio(online, total) {
    return I18n.formatNumber(online) + "/" + I18n.formatNumber(total)
  }

  function open() {
    if (locked || opened) return
    opened = true
    if (!composing) {
      directory.reset()
      refresh()
    }
  }

  function close() {
    opened = false
    pairing = ""
    if (!sendJob.running) clearDraft()
    directory.reset()
  }

  function toggle() { if (opened) close(); else open() }

  // The keyboard shortcut and right click land in the same recipient search.
  function compose() {
    open()
    if (opened && overview) directory.focusSearch()
  }

  function begin(target) {
    if (busy || !opened || choices.indexOf(target) < 0) return
    recipient = target
    const ns = Model.namespaceOf(target)
    sender = Model.suggest(agents, sources, remembered[ns], setting("defaultSender", ""))
    editor.errorCode = ""
    composing = true
    Qt.callLater(function() {
      if (root.opened && root.composing) editor.focusEditor()
    })
  }

  function chooseSender(address) {
    if (busy || sources.indexOf(address) < 0) return
    sender = address
    editor.errorCode = ""
  }

  function showPairing(ns) {
    if (busy || !overview || !/^[a-z][a-z0-9_-]{0,31}$/.test(ns)) return
    pairing = ns
    viewport.contentY = 0
    Qt.callLater(function() { if (root.pairing) setup.focusItem.forceActiveFocus() })
  }

  function clearDraft() {
    composing = false
    recipient = ""
    sender = ""
    editor.clear()
  }

  function back() {
    if (busy) return
    if (overview) { close(); return }
    if (pairing) pairing = ""
    else clearDraft()
    directory.focusSearch()
    refresh()
  }

  function refresh() {
    questions.refresh()
    refreshDirectory()
  }

  function refreshDirectory() {
    if (locked || !overview || statusJob.running) return
    statusJob.session = session
    statusJob.start(["directory"])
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
    delivery.start(Model.deliveryArgs(lastFrom, lastId, lastTarget))
  }

  Component.onCompleted: Qt.callLater(function(){ if (root.period > 0) root.refreshDirectory() })
  onLockedChanged: {
    if (locked) {
      session++
      button.hideOwnTooltip()
      close()
      questions.lock()
      book = Model.directory([])
      remoteUntil = ({})
      remembered = ({})
      loaded = false
      problem = ""
      unavailable = false
      hiddenNamespaces = ""
    } else if (period > 0) Qt.callLater(root.refreshDirectory)
  }
  Timer {
    running: root.period > 0 && !root.locked && root.overview
    repeat: true
    interval: (root.observing && Object.keys(root.remoteUntil).length ? 15 : Math.max(15, root.period)) * 1000
    onTriggered: root.refreshDirectory()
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
      && root.receipt !== "replied" && root.checks < 15 && !root.updateRequired
    repeat: true
    onTriggered: { root.checks++; root.checkDelivery() }
  }

  Request {
    id: statusJob
    property int session
    onResult: function(data) {
      // Share a lookup across open/close, but never across a lock or a successful send.
      if (!root.overview || root.locked) return
      if (session !== root.session) {
        if (root.opened || root.period > 0) Qt.callLater(root.refreshDirectory)
        return
      }
      root.noticeClient(data)
      root.problem = data.ok || root.updateRequired ? "" : (data.error || "failed")
      root.unavailable = data.unavailable > 0 || !!data.partial
      root.hiddenNamespaces = Model.hiddenNames(data.ambiguous)
      if (data.ok && data.folded) directory.restoreFolds(data.folded)
      root.activityClock = Date.now()
      root.remoteUntil = Model.deadlines(data.validForMs, root.activityClock)
      root.book = Model.readDirectory(data)
      root.remembered = data.ok && data.remembered ? data.remembered : ({})
      root.loaded = true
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
      root.noticeClient(data)
      if (data.ok && /^[a-f0-9-]{36}$/.test(data.id)) {
        root.lastTarget = targetAddress
        root.lastFrom = forSender
        root.lastId = data.id
        root.receipt = "saved"
        root.checks = 0
        root.clearDraft()
        if (!root.locked) {
          // A lookup started before this send may still have the previous sender.
          if (statusJob.running) root.session++
          const recent = Object.assign({}, root.remembered)
          recent[Model.namespaceOf(targetAddress)] = forSender
          root.remembered = recent
        }
        if (root.opened) {
          directory.reset()
          directory.focusSearch()
        }
      } else {
        editor.errorCode = data.error || "uncertain"
        if (!root.opened) {
          root.lastId = ""
          root.lastTarget = targetAddress
          root.receipt = Model.failedReceipt(data.error)
          root.clearDraft()
        }
      }
    }
  }

  Request {
    id: delivery
    property string mid
    onResult: function(data) {
      root.noticeClient(data)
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
    active: !root.locked && (root.updateRequired || !!root.problem || root.unavailable || root.receiptWarning
      || questions.unavailable)
    labelVisible: false
    hasVisualContent: true
    fixedWidth: root.vertical ? -1 : Math.max(Style.bar.iconSlot, markRow.implicitWidth + Style.space(10))
    fixedHeight: root.vertical ? Math.max(Style.bar.iconSlot, markRow.implicitHeight + Style.space(10)) : -1
    tooltipText: root.updateRequired ? "SuproWire\n" + strings.t("error.update_required")
      : strings.t("tooltip").arg(root.loaded && !root.problem ? root.ratio : "—")
      .arg(root.loaded && !root.problem ? root.localRatio : "—")
      + (questions.count ? "\n" + questions.title : "")
      + (questions.unavailable ? "\n" + strings.t("error.questions") : "")
    onTooltipTextChanged: {
      if (tooltipHovered && bar && !root.opened && !root.locked) bar.showTooltip(button, tooltipText)
    }

    Grid {
      id: markRow
      anchors.centerIn: parent
      columns: root.vertical ? 1 : 2
      horizontalItemAlignment: Grid.AlignHCenter
      verticalItemAlignment: Grid.AlignVCenter
      spacing: Style.space(4)
      scale: button.pressScale
      WireMark {
        size: Math.max(1, Math.min(root.barSize - Style.space(4), Style.space(22)))
        Rectangle {
          visible: button.active
          anchors.right: parent.right
          anchors.bottom: parent.bottom
          width: Style.space(7)
          height: width
          radius: width / 2
          color: button.activeColor
        }
      }
      Rectangle {
        visible: !root.locked && !root.updateRequired && questions.count > 0
        height: Math.min(root.barSize, Style.space(18))
        width: Math.min(root.vertical ? root.barSize : Infinity,
          Math.max(height, countLabel.implicitWidth + Style.space(8)))
        radius: height / 2
        color: root.wireMint
        Plain {
          id: countLabel
          anchors.fill: parent
          text: I18n.formatNumber(questions.count)
          horizontalAlignment: Text.AlignHCenter
          color: root.lightPanel ? "#ffffff" : "#10233a"
          font.family: button.fontFamily
          font.pixelSize: Style.font.bodySmall
          font.bold: true
          fontSizeMode: Text.Fit
          minimumPixelSize: Style.space(8)
          renderType: Text.NativeRendering
        }
      }
    }
    onPressed: function(b) {
      if (b === Qt.RightButton) root.compose()
      else if (b === Qt.MiddleButton) { root.refresh(); root.checkDelivery() }
      else root.toggle()
    }
  }

  Ui.KeyboardPanel {
    id: panel
    anchorItem: button
    bar: root.bar
    owner: root
    open: root.opened && !root.snipping
    focusTarget: root.composing ? editor.focusItem : root.pairing ? setup.focusItem
      : root.updateRequired ? focusBox : directory.focusItem
    contentWidth: panel.fittedContentWidth(Style.space(405))
    contentHeight: panel.fittedContentHeight(stack.implicitHeight)

    Item {
      id: focusBox
      anchors.fill: parent
      Keys.onEscapePressed: root.back()
      Keys.onPressed: function(event) {
        if (root.composing && (event.key === Qt.Key_Enter || event.key === Qt.Key_Return)
          && (event.modifiers & Qt.ControlModifier)) {
          event.accepted = true
          root.send()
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
            id: banner
            width: parent.width
            spacing: Style.space(6)
            Action {
              visible: !root.overview
              text: "←"
              enabled: !root.busy
              tooltipText: strings.t(root.pairing ? "return" : "back")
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
                visible: !root.overview
                Layout.fillWidth: true
                text: strings.t(root.pairing ? "connect" : "sendTo")
                color: root.muted
                font.pixelSize: Style.font.bodySmall
              }
            }
            Plain {
              visible: root.overview && root.loaded && !root.problem && !root.updateRequired
              color: root.muted
              text: root.ratio
            }
            Action { text: "×"; tooltipText: strings.t("close"); onClicked: root.close() }
          }

          Questions {
            id: questions
            width: parent.width
            app: root
            strings: stringsRef
            visible: showing && !directory.query && hasContent
          }

          Plain {
            id: notice
            width: parent.width
            visible: root.overview && text !== ""
            wrapMode: Text.Wrap
            color: root.problem || root.updateRequired ? Commons.Color.urgent : root.muted
            text: {
              if (root.updateRequired) return strings.t("error.update_required")
              if (!root.loaded) return ""
              if (root.problem) return strings.t("error." + root.problem, strings.t("error.failed"))
              const notices = []
              if (root.unavailable) notices.push(strings.t("partial"))
              if (root.hiddenNamespaces) notices.push(strings.t("ambiguous").arg(root.hiddenNamespaces))
              if (!notices.length && !root.agents.length) notices.push(strings.t("pair"))
              return notices.join("\n")
            }
          }

          RowLayout {
            id: receiptRow
            visible: root.overview && root.receipt !== "" && !root.updateRequired
            width: parent.width
            Plain {
              Layout.fillWidth: true
              text: root.receiptError ? root.lastTarget + " · " + strings.t(root.receipt)
                : root.receipt ? strings.t("receipt." + root.receipt).arg(root.lastTarget) : ""
              wrapMode: Text.WrapAnywhere
              color: root.receiptWarning ? Commons.Color.warning
                : root.receipt === "read" || root.receipt === "replied" ? root.wireMint : root.wireBlue
            }
            Action {
              text: "×"
              tooltipText: strings.t("dismiss")
              onClicked: { root.receipt = ""; root.lastId = "" }
            }
          }

          Directory {
            id: directory
            visible: root.overview && !root.updateRequired
            width: parent.width
            app: root
            strings: stringsRef
            availableHeight: panel.availableCardHeight - panel.verticalContentInset - banner.height - stack.spacing
              - (questions.visible ? questions.height + stack.spacing : 0)
              - (notice.visible ? notice.height + stack.spacing : 0)
              - (receiptRow.visible ? receiptRow.height + stack.spacing : 0)
          }

          Pairing {
            id: setup
            visible: !!root.pairing
            width: parent.width
            app: root
            strings: stringsRef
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
  onComposingChanged: viewport.contentY = 0
}
