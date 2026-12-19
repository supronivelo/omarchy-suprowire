import QtQuick
import qs.Commons
import qs.Ui as Ui
import "Model.js" as Model

Column {
  id: guide
  required property var app
  required property var strings
  readonly property Item focusItem: copy
  property bool copied: false
  spacing: Style.space(12)
  onVisibleChanged: copied = false

  Plain {
    width: parent.width
    wrapMode: Text.Wrap
    text: guide.strings.t("setupIntro").arg(guide.app.pairing)
  }
  Plain {
    width: parent.width
    wrapMode: Text.Wrap
    color: guide.app.muted
    text: guide.strings.t("setupSteps")
  }
  Ui.TextField {
    id: command
    width: parent.width
    readOnly: true
    selectByMouse: true
    foreground: guide.app.ink
    text: Model.setupCommand(guide.app.pairing)
  }
  Action {
    id: copy
    width: parent.width
    text: guide.strings.t(guide.copied ? "copied" : "copyCommand")
    selected: true
    foreground: guide.app.wireBlue
    onClicked: {
      command.selectAll()
      command.copy()
      command.deselect()
      guide.copied = true
    }
  }
  Action {
    width: parent.width
    text: guide.strings.t("checkAgain")
    bordered: true
    onClicked: guide.app.back()
  }
}
