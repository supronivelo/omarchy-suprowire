import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

Rectangle {
  id: item
  required property var entry
  required property var app
  required property var strings
  required property bool highlighted
  readonly property var row: entry.row
  readonly property bool canPick: entry.sources.length > 0
  readonly property string client: row.client === "codex" ? "Codex" : row.client === "claude" ? "Claude Code" : ""
  readonly property string project: Model.clean(row.project)
  readonly property string detail: row.team ? strings.t("team")
    : project && project !== entry.ns ? project
    : client.toLowerCase().split(" ")[0] === entry.name ? "" : client
  implicitHeight: Style.space(34)
  radius: Style.cornerRadius
  color: canPick && (hover.hovered || highlighted) ? Style.hoverFillFor(app.ink, app.accent) : "transparent"

  RowLayout {
    anchors.fill: parent
    anchors.leftMargin: Style.space(item.row.creation_type === "automatic" ? 24 : 7)
    anchors.rightMargin: Style.space(9)
    spacing: Style.space(9)
    Plain {
      text: item.row.team ? "󰀄" : item.row.local ? "" : "󰍹"
      color: item.row.team ? item.app.wireBlue : item.app.muted
      font.pixelSize: Style.font.iconLarge
    }
    Plain {
      text: item.entry.label
      Layout.maximumWidth: parent.width * (detailText.visible ? 0.43 : 0.57)
      elide: Text.ElideMiddle
      font.bold: item.canPick
    }
    Plain {
      id: detailText
      visible: text !== ""
      text: item.detail
      Layout.fillWidth: true
      Layout.preferredWidth: 1
      color: item.app.muted
      font.pixelSize: Style.font.bodySmall
    }
    Item { visible: !detailText.visible; Layout.fillWidth: true }
    Plain {
      visible: !item.row.team
      font.pixelSize: Style.font.bodySmall
      text: (Model.connected(item.row) ? "● " : "○ ") + item.strings.t("state." + Model.status(item.row))
      color: Model.ready(item.row) ? item.app.wireMint
        : Model.connected(item.row) ? item.app.wireBlue
        : item.row.state === "uncertain" ? Commons.Color.warning : item.app.muted
    }
    Plain {
      text: item.canPick ? "›" : " "
      color: item.app.wireBlue
      font.pixelSize: Style.font.title
    }
  }

  HoverHandler { id: hover; cursorShape: item.canPick ? Qt.PointingHandCursor : Qt.ArrowCursor }
  TapHandler { enabled: item.canPick; onTapped: item.app.begin(item.entry.agent) }
  Controls.ToolTip {
    visible: hover.hovered && item.app.opened && item.app.overview && !item.app.loading
    delay: 600
    contentItem: Plain {
      text: item.entry.agent
        + (item.row.creation_type === "generated" ? "\n" + item.strings.t("generatedName") : "")
        + (item.canPick ? "" : "\n" + item.strings.t("noRoute"))
      font.pixelSize: Style.font.bodySmall
    }
    background: Rectangle {
      color: Commons.Color.popups.background
      radius: Style.cornerRadius
      border.color: Qt.alpha(item.app.ink, 0.3)
    }
  }
}
