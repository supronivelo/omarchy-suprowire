import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui
import "Model.js" as Model

Column {
  id: draft
  required property var app
  required property var strings
  property string token: ""
  property int serial: 0
  property string errorCode: ""
  property string requestKey: ""
  property string previous: ""
  readonly property string message: body.text
  readonly property Item focusItem: app.sender ? body : fromPicker
  readonly property bool waiting: !!app.recipientRow && ["offline", "off", "registered", "paused"].indexOf(app.recipientRow.state) >= 0
  spacing: Style.space(10)

  function keyFor(sender, recipient, text) {
    const payload = JSON.stringify([sender, recipient, text, token])
    if (previous !== payload) {
      previous = payload
      requestKey = Model.requestId()
    }
    return requestKey
  }

  function focusEditor() {
    if (app.sender) body.forceActiveFocus()
    else if (app.sources.length && !fromPicker.popupOpen) fromPicker.open()
  }

  function dropImage() {
    if (token) app.discard(token)
    token = ""
  }

  function clear() {
    serial++
    destination.close()
    fromPicker.close()
    body.clear()
    dropImage()
    previous = ""
    requestKey = ""
    errorCode = ""
  }

  function receive(kind, data) {
    if (!data.ok) {
      errorCode = data.error === "cancelled" ? "" : (data.error || "failed")
    } else if (kind === "region") {
      if (!/^[0-9a-f]{32}$/.test(data.token)) { errorCode = "invalid_capture"; return }
      dropImage()
      token = data.token
    } else if (typeof data.text === "string" && data.text.length + message.length + (message ? 2 : 0) <= 16000) {
      body.insert(message.length, (message ? "\n\n" : "") + data.text)
      body.cursorPosition = body.length
    } else errorCode = "too_large"
    body.forceActiveFocus()
  }

  Ui.SearchableDropdown {
    id: destination
    width: parent.width
    label: draft.strings.t("to")
    enabled: !draft.app.busy && options.length > 0
    options: draft.app.choices
    value: draft.app.recipient
    triggerLabel: draft.strings.t("pick")
    placeholderText: draft.strings.t("search")
    onChanged: function(value) {
      draft.app.begin(value)
    }
  }

  Ui.SearchableDropdown {
    id: fromPicker
    width: parent.width
    label: draft.strings.t("from")
    enabled: !draft.app.busy && options.length > 0
    options: draft.app.sources
    value: draft.app.sender
    triggerLabel: draft.strings.t("pickSender")
    placeholderText: draft.strings.t("search")
    onChanged: function(value) {
      draft.app.chooseSender(value)
      Qt.callLater(function() { body.forceActiveFocus() })
    }
  }

  Plain {
    width: parent.width
    wrapMode: Text.Wrap
    visible: text !== ""
    color: draft.waiting ? Commons.Color.warning : draft.app.muted
    text: draft.waiting ? draft.strings.t("waiting") : ""
  }

  RowLayout {
    width: parent.width
    spacing: Style.space(5)
    enabled: !draft.app.busy
    Repeater {
      model: ["selection", "clipboard", "region"]
      Action {
        required property string modelData
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        bordered: true
        text: draft.strings.t(modelData)
        onClicked: draft.app.capture(modelData)
      }
    }
  }

  RowLayout {
    width: parent.width
    visible: draft.token !== ""
    Image {
      Layout.preferredHeight: Style.space(90)
      Layout.fillWidth: true
      sourceSize.width: 700
      fillMode: Image.PreserveAspectFit
      cache: false
      source: !draft.token ? "" : "file://" + Quickshell.env("XDG_RUNTIME_DIR").split("/").map(encodeURIComponent).join("/")
        + "/suprowire-omarchy/" + draft.token + "/region.png"
    }
    Action {
      text: "×"
      enabled: !draft.app.busy
      tooltipText: draft.strings.t("remove")
      onClicked: draft.dropImage()
    }
  }

  Controls.ScrollView {
    id: scroll
    width: parent.width
    height: Style.space(124)
    clip: true
    Controls.ScrollBar.horizontal.policy: Controls.ScrollBar.AlwaysOff
    Controls.TextArea {
      id: body
      textFormat: TextEdit.PlainText
      wrapMode: TextEdit.Wrap
      placeholderText: draft.strings.t("placeholder")
      placeholderTextColor: draft.app.muted
      color: draft.app.ink
      selectionColor: draft.app.accent
      selectedTextColor: Commons.Color.popups.background
      font.family: Style.font.family
      font.pixelSize: Style.font.body
      readOnly: draft.app.busy
      padding: Style.space(10)
      background: Rectangle {
        color: Qt.alpha(draft.app.ink, 0.05)
        border.color: body.activeFocus ? draft.app.accent : Qt.alpha(draft.app.ink, 0.28)
        radius: Style.cornerRadius
      }
      Keys.onPressed: function(event) {
        if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab) {
          event.accepted = true
          body.nextItemInFocusChain(event.key === Qt.Key_Tab).forceActiveFocus()
        } else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && (event.modifiers & Qt.ControlModifier)) {
          event.accepted = true
          draft.app.send()
        }
      }
    }
  }
  Plain {
    width: parent.width
    visible: !!draft.app.sender
    text: draft.strings.t(Model.ownRemote(draft.app.sender, draft.app.recipient)
      ? "remoteReply" : "reply").arg(draft.app.sender)
    wrapMode: Text.WrapAnywhere
    color: draft.app.muted
    font.pixelSize: Style.font.bodySmall
  }
  Plain {
    width: parent.width
    visible: text !== ""
    text: draft.message.length > 16000 ? draft.strings.t("error.too_large")
      : draft.errorCode ? draft.strings.t("error." + draft.errorCode, draft.strings.t("error.failed")) : ""
    wrapMode: Text.Wrap
    color: Commons.Color.warning
  }
  Action {
    width: parent.width
    foreground: draft.app.accent
    selected: true
    enabled: draft.app.canSend
    text: draft.strings.t(draft.app.busy ? "working" : "send")
    onClicked: draft.app.send()
  }
}
