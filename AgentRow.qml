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
  readonly property string computer: Model.clean(row.computer, 64)
  readonly property string detail: [client, project, computer].filter(Boolean).join(" · ")
  // Codicons in the Nerd Font: the chat's app in place of the status dot.
  readonly property string clientIcon: row.client === "codex" ? "\uEC81" : row.client === "claude" ? "\uEC82" : ""
  // The icon names the app and the heading the project. Only another
  // computer's name is left for the line under the address.
  readonly property string label: computer
  readonly property string connection: Model.status(row)
  readonly property string diagnostic: Model.statusDetail(row)
  readonly property string nextStep: Model.nextStep(row)
  readonly property bool blocked: connection === "needs_action"
  readonly property string visibility: Model.visibility(row)
  readonly property string activity: Model.activity(row)
  readonly property string reason: Model.activityReason(row)
  // A closed chat here keeps its state over Idle or Sleeping, as in the macOS app.
  readonly property bool reported: activity !== "" && activity !== "unknown"
    && !(closed && (activity === "idle" || activity === "sleeping"))
  readonly property string stateLabel: strings.t(closed ? "state.closed" : "state." + connection)
  readonly property string activityLabel: activity ? strings.t(Model.activityKey(row)) : ""
  readonly property string reasonLabel: reason ? strings.t("reason." + reason) : ""
  readonly property string activityDetail: [activityLabel,
    activity === "sleeping" ? strings.t("activity.sleepingHint") : reasonLabel].filter(Boolean).join(" · ")
  readonly property bool connected: connection === "ready" || connection === "online"
  // Your chat here is Online only while its window is closed: yellow, as in
  // `suprowire status` and the macOS app. Contacts and other computers stay green.
  readonly property bool closed: connection === "online" && row.local === true
  readonly property color stateColor: closed ? Commons.Color.warning : connected ? app.wireMint : blocked ? Commons.Color.urgent : app.muted
  readonly property string explanationText: blocked ? nextStep : reported ? reasonLabel : ""
  implicitHeight: mainRow.height + (explanationText ? explanation.implicitHeight + Style.space(4) : 0)
  radius: Style.cornerRadius
  Accessible.role: canPick ? Accessible.Button : Accessible.StaticText
  Accessible.name: [entry.agent, client, computer, stateLabel, reported ? activityDetail : "",
    diagnostic ? strings.t("detail." + diagnostic) : "", nextStep].filter(Boolean).join(" · ")
  Accessible.onPressAction: if (canPick) app.begin(entry.agent)
  color: canPick && (hover.hovered || highlighted) ? Style.hoverFillFor(app.ink, app.accent) : "transparent"

  RowLayout {
    id: mainRow
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.top: parent.top
    anchors.leftMargin: Style.space(15)
    anchors.rightMargin: Style.space(9)
    // A second line gets room above and below so rows don't run together.
    height: Math.max(Style.space(29), implicitHeight + (item.label ? Style.space(8) : 0))
    spacing: Style.space(9)
    Item {
      Layout.preferredWidth: Style.space(18)
      Layout.fillHeight: true
      // The app's icon takes the dot's state color. Offline icons fade.
      Plain {
        visible: !!item.clientIcon
        anchors.centerIn: parent
        text: item.clientIcon
        color: item.stateColor
        opacity: item.connection === "offline" ? 0.6 : 1
        font.pixelSize: Style.font.icon
      }
      Rectangle {
        visible: !item.clientIcon
        anchors.centerIn: parent
        width: Style.space(8)
        height: width
        radius: width / 2
        color: item.connection === "offline" ? "transparent" : item.stateColor
        border.width: item.connection === "offline" ? 1 : 0
        border.color: item.stateColor
      }
    }
    // The address and, for your own chat elsewhere, that computer's name.
    ColumnLayout {
      Layout.fillWidth: true
      Layout.minimumWidth: 0
      spacing: 0
      Plain {
        text: item.entry.agent
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        elide: Text.ElideMiddle
        font.bold: item.canPick
      }
      Plain {
        visible: !!item.label
        text: item.label
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        elide: Text.ElideRight
        color: item.app.muted
        font.pixelSize: Style.font.bodySmall
      }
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
      text: item.stateLabel
      color: item.connected ? item.app.muted : item.stateColor
    }
    Plain {
      text: item.canPick ? "›" : " "
      color: item.app.wireBlue
      font.pixelSize: Style.font.title
    }
  }

  // The reason for a reported activity, or the CLI's next step for a chat that needs action.
  Plain {
    id: explanation
    visible: !!item.explanationText
    anchors.top: mainRow.bottom
    anchors.topMargin: -Style.space(3)
    anchors.left: mainRow.left
    anchors.leftMargin: Style.space(18) + mainRow.spacing
    anchors.right: mainRow.right
    text: item.explanationText
    wrapMode: Text.Wrap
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
        + "\n" + item.strings.t(item.kind === "other" && item.connected
          ? "agent.elsewhere" : "agent." + item.kind)
        + " · " + item.stateLabel
        + (item.activityDetail ? "\n" + item.activityDetail : "")
        + (item.row.remote ? "\n" + item.strings.t("otherWorkspace") : "")
        + (item.visibility ? "\n" + item.strings.t("visibility." + item.visibility) : "")
        + (item.detail ? "\n" + item.detail : "")
        + (item.diagnostic ? "\n" + item.strings.t("detail." + item.diagnostic) : "")
        + (item.nextStep && !item.blocked ? "\n" + item.nextStep : "")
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
