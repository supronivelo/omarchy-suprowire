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
  readonly property string detail: row.remote ? strings.t("ownAgent") : row.team ? strings.t("team")
    : [client, project].filter(Boolean).join(" · ")
  readonly property string connection: Model.status(row)
  readonly property string diagnostic: Model.statusDetail(row)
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
      text: item.entry.agent
      Layout.fillWidth: true
      Layout.minimumWidth: 0
      elide: Text.ElideMiddle
      font.bold: item.canPick
    }
    Plain {
      visible: item.diagnostic === "desktop_blocked"
      text: "⚠"
      color: Commons.Color.warning
      font.pixelSize: Style.font.iconLarge
    }
    Plain {
      Layout.minimumWidth: implicitWidth
      font.pixelSize: Style.font.bodySmall
      text: (item.connection === "paused" ? "󰏤 " : item.connection === "unknown" ? "? "
        : item.connection === "offline" ? "○ " : "● ") + item.strings.t("state." + item.connection)
      color: item.connection === "online" ? item.app.wireMint
        : item.connection === "connecting" || item.row.state === "uncertain" ? Commons.Color.warning
        : item.app.muted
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
        + (item.detail ? "\n" + item.detail : "")
        + (item.diagnostic ? "\n" + item.strings.t("state." + item.diagnostic) : "")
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
