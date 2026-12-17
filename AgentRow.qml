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
  readonly property var row: Model.withActivity(entry.row, app.activityByPin, app.remoteUntil, app.activityClock)
  readonly property bool canPick: entry.sources.length > 0
  readonly property string client: row.client === "codex" ? "Codex" : row.client === "claude" ? "Claude Code" : ""
  readonly property string project: Model.clean(row.project)
  readonly property string kind: entry.kind
  readonly property string detail: [client, project].filter(Boolean).join(" · ")
  readonly property string connection: Model.status(row)
  readonly property string diagnostic: Model.statusDetail(row)
  readonly property string activity: Model.activity(row)
  readonly property string reason: Model.activityReason(row)
  readonly property bool reported: activity !== "" && activity !== "unknown"
  readonly property string activityLabel: activity ? strings.t(Model.activityKey(row)) : ""
  readonly property string reasonLabel: reason ? strings.t("reason." + reason) : ""
  readonly property string activityDetail: [activityLabel,
    activity === "sleeping" ? strings.t("activity.sleepingHint") : reasonLabel].filter(Boolean).join(" · ")
  readonly property color stateColor: connection === "online" ? app.wireMint
    : connection === "connecting" || row.state === "uncertain" ? Commons.Color.warning : app.muted
  implicitHeight: mainRow.height + (reported && reasonLabel ? explanation.implicitHeight + Style.space(4) : 0)
  radius: Style.cornerRadius
  Accessible.role: canPick ? Accessible.Button : Accessible.StaticText
  Accessible.name: [entry.agent, strings.t("state." + connection), activityDetail,
    diagnostic ? strings.t("state." + diagnostic) : ""].filter(Boolean).join(" · ")
  Accessible.onPressAction: if (canPick) app.begin(entry.agent)
  color: canPick && (hover.hovered || highlighted) ? Style.hoverFillFor(app.ink, app.accent) : "transparent"

  RowLayout {
    id: mainRow
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.top: parent.top
    anchors.leftMargin: Style.space(15)
    anchors.rightMargin: Style.space(9)
    height: Math.max(Style.space(29), implicitHeight)
    spacing: Style.space(9)
    Item {
      Layout.preferredWidth: Style.space(18)
      Layout.fillHeight: true
      Rectangle {
        anchors.centerIn: parent
        width: Style.space(8)
        height: width
        radius: width / 2
        color: item.connection === "offline" ? "transparent" : item.stateColor
        border.width: item.connection === "offline" ? 1 : 0
        border.color: item.stateColor
      }
    }
    Plain {
      text: item.entry.agent
      Layout.fillWidth: true
      Layout.minimumWidth: 0
      elide: Text.ElideMiddle
      font.bold: item.canPick
    }
    Plain {
      visible: item.diagnostic === "desktop_blocked" && !item.reported
      text: "⚠"
      color: Commons.Color.warning
      font.pixelSize: Style.font.iconLarge
    }
    ActivityBadge {
      visible: item.reported
      Layout.maximumWidth: mainRow.width * 0.48
      app: item.app
      activity: item.activity
      label: item.activityLabel
    }
    Plain {
      visible: !item.reported
      Layout.maximumWidth: mainRow.width * 0.48
      font.pixelSize: Style.font.bodySmall
      text: item.strings.t("state." + item.connection)
      color: item.connection === "online" ? item.app.muted : item.stateColor
    }
    Plain {
      text: item.canPick ? "›" : " "
      color: item.app.wireBlue
      font.pixelSize: Style.font.title
    }
  }

  Plain {
    id: explanation
    visible: item.reported && !!item.reasonLabel
    anchors.top: mainRow.bottom
    anchors.topMargin: -Style.space(3)
    anchors.left: mainRow.left
    anchors.leftMargin: Style.space(18) + mainRow.spacing
    anchors.right: mainRow.right
    text: item.reasonLabel
    color: Qt.alpha(item.app.ink, 0.87)
    font.pixelSize: Style.font.bodySmall
  }

  HoverHandler { id: hover; cursorShape: item.canPick ? Qt.PointingHandCursor : Qt.ArrowCursor }
  TapHandler { enabled: item.canPick; onTapped: item.app.begin(item.entry.agent) }
  Controls.ToolTip {
    visible: hover.hovered && item.app.opened && item.app.overview && !item.app.loading
    delay: 600
    contentItem: Plain {
      text: item.entry.agent
        + "\n" + item.strings.t(item.kind === "other" && item.connection === "online"
          ? "agent.elsewhere" : "agent." + item.kind)
        + " · " + item.strings.t("state." + item.connection)
        + (item.activityDetail ? "\n" + item.activityDetail : "")
        + (item.row.remote ? "\n" + item.strings.t("otherWorkspace") : "")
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
