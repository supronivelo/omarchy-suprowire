import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

Column {
  id: item
  required property var row
  required property var strings
  required property bool first
  required property bool canPick
  required property bool isSender
  required property bool highlighted
  required property color readyColor
  required property color connectedColor
  signal picked()
  readonly property color ink: Commons.Color.popups.text
  readonly property color muted: Qt.alpha(ink, 0.75)
  readonly property string client: row.client === "codex" ? "Codex" : row.client === "claude" ? "Claude Code" : ""
  readonly property string project: Model.clean(row.project)
  readonly property string details: [client, project, isSender ? strings.t("sender") : ""].filter(Boolean).join(" · ")

  RowLayout {
    visible: item.first
    height: Style.space(27)
    width: parent.width
    Plain {
      text: item.strings.t(item.row.team ? "team" : "mine")
      color: item.muted
      font.bold: true
      font.pixelSize: Style.font.bodySmall
    }
    Rectangle { Layout.fillWidth: true; height: 1; color: Qt.alpha(item.ink, 0.2) }
  }
  Rectangle {
    width: parent.width
    height: Style.space(item.details ? 48 : 37)
    radius: Style.cornerRadius
    color: item.canPick && (hover.hovered || item.highlighted) ? Style.hoverFillFor(item.ink, Commons.Color.accent) : "transparent"
    RowLayout {
      anchors.fill: parent
      anchors.leftMargin: Style.space(5)
      anchors.rightMargin: Style.space(8)
      spacing: Style.space(10)
      Plain {
        text: item.row.team ? "󰀄" : item.row.local ? "" : "󰍹"
        color: item.isSender || item.row.team ? Commons.Color.accent : item.muted
        font.pixelSize: Style.font.iconLarge
      }
      Column {
        Layout.fillWidth: true
        Plain {
          width: parent.width
          text: item.row.agent
          elide: Text.ElideMiddle
          font.bold: item.isSender
        }
        Plain {
          visible: text !== ""
          width: parent.width
          text: item.details
          color: item.muted
          font.pixelSize: Style.font.bodySmall
        }
      }
      Plain {
        visible: !item.row.team
        font.pixelSize: Style.font.bodySmall
        text: (Model.connected(item.row) ? "● " : "○ ") + item.strings.t("state." + Model.status(item.row))
        color: Model.ready(item.row) ? item.readyColor
          : Model.connected(item.row) ? item.connectedColor
          : item.row.state === "uncertain" ? Commons.Color.warning : item.muted
      }
      Plain {
        text: item.canPick ? "›" : " "
        color: Commons.Color.accent
        font.pixelSize: Style.font.title
      }
    }
    HoverHandler { id: hover; cursorShape: item.canPick ? Qt.PointingHandCursor : Qt.ArrowCursor }
    TapHandler { enabled: item.canPick; onTapped: item.picked() }
  }
}
