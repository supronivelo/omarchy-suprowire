import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import qs.Commons
import qs.Ui as Ui
import "Model.js" as Model

Column {
  id: directory
  required property var app
  required property var strings
  required property real availableHeight
  readonly property Item focusItem: search
  property var folded: ({})
  property var edits: ({})
  readonly property var labels: ({
    local: strings.t("agent.local"), other: strings.t("group.other"),
    team: strings.t("group.team"), automatic: strings.t("automaticSenders")
  })
  readonly property string query: search.text.trim()
  readonly property var listing: Model.listing(app.book.groups, query, folded, labels)
  spacing: Style.space(7)

  function reset() {
    search.clear()
    people.currentIndex = -1
    people.positionViewAtBeginning()
    if (app.locked) {
      folded = ({})
      edits = ({})
    }
  }

  function focusSearch() {
    search.forceActiveFocus()
    search.selectAll()
  }

  function fold(entry) {
    if (query) return
    keepPosition()
    const key = entry.foldKey || entry.ns
    edits[key] = !entry.collapsed
    saveJob.pending[key] = edits[key]
    folded = Object.assign({}, folded, edits)
    saveJob.flush()
    search.forceActiveFocus()
  }

  // Replacing a ListView model resets the viewport, even if only rows below
  // the clicked heading changed. Clamp to the end when the list shrinks.
  function keepPosition() {
    if (!query && app.opened && !people.atYBeginning)
      Qt.callLater(restorePosition, people.contentY - people.originY)
  }

  function restorePosition(offset) {
    if (query || !app.opened) return
    people.forceLayout()
    people.contentY = people.originY + Math.max(0, Math.min(offset, people.contentHeight - people.height))
  }

  // A directory refresh can start before a click and finish after its save.
  // Keep the new setting until we see it reflected in a later snapshot.
  function restoreFolds(saved) {
    keepPosition()
    for (const key of Object.keys(edits))
      if (saved[key] === edits[key]) delete edits[key]
    folded = Object.assign({}, saved, edits)
  }

  Request {
    id: saveJob
    program: "preferences.py"
    property var pending: ({})
    function flush() {
      if (running || !Object.keys(pending).length) return
      start(["save"], JSON.stringify(pending))
      pending = ({})
    }
    onResult: Qt.callLater(flush)
  }

  function selectable(entry) {
    return entry && (entry.connect || (entry.sources && entry.sources.length))
  }

  function move(direction) {
    const n = listing.length
    if (!n) return
    let i = people.currentIndex
    if (i < 0 && direction < 0) i = 0
    for (let count = 0; count < n; count++) {
      i = (i + direction + n) % n
      if (selectable(listing[i])) {
        people.currentIndex = i
        people.positionViewAtIndex(i, ListView.Contain)
        return
      }
    }
  }

  function pick() {
    if (!selectable(listing[people.currentIndex])) move(1)
    const entry = listing[people.currentIndex]
    if (!selectable(entry)) return
    if (entry.connect) app.showPairing(entry.ns)
    else app.begin(entry.agent)
  }

  // The list can reset its current index to a header when it applies a new model.
  function highlightMatch() {
    if (query && !selectable(listing[people.currentIndex])) move(1)
  }
  onListingChanged: {
    people.currentIndex = -1
    if (query) Qt.callLater(highlightMatch)
  }

  Ui.TextField {
    id: search
    width: parent.width
    foreground: directory.app.ink
    placeholderText: directory.strings.t(directory.app.loading && !directory.app.choices.length ? "loading" : "searchAgents")
    placeholderTextColor: directory.app.muted
    maximumLength: 128
    horizontalPadding: Style.space(32)
    onTextChanged: people.positionViewAtBeginning()
    Keys.onUpPressed: directory.move(-1)
    Keys.onDownPressed: directory.move(1)
    Keys.onReturnPressed: directory.pick()
    Keys.onEnterPressed: directory.pick()
    Keys.onEscapePressed: { if (text) clear(); else directory.app.close() }
    Plain {
      anchors.left: parent.left
      anchors.leftMargin: Style.space(10)
      anchors.verticalCenter: parent.verticalCenter
      text: "󰍉"
      color: directory.app.muted
      font.pixelSize: Style.font.iconLarge
    }
    Action {
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      visible: !!search.text
      text: "×"
      tooltipText: directory.strings.t("clear")
      onClicked: { search.clear(); search.forceActiveFocus() }
    }
  }

  Plain {
    width: parent.width
    visible: !!directory.query && people.count === 0 && !directory.app.loading
    text: directory.strings.t("noMatches")
    color: directory.app.muted
    horizontalAlignment: Text.AlignHCenter
  }

  ListView {
    id: people
    readonly property bool scrollable: contentHeight > height + 1
    width: parent.width
    height: Math.min(contentHeight, Style.space(570),
      Math.max(Style.space(100), directory.availableHeight - search.height - directory.spacing))
    visible: count > 0
    model: directory.listing
    clip: true
    currentIndex: -1
    boundsBehavior: Flickable.StopAtBounds
    Controls.ScrollBar.vertical: Controls.ScrollBar {
      policy: people.scrollable ? Controls.ScrollBar.AlwaysOn : Controls.ScrollBar.AsNeeded
    }

    delegate: Loader {
      id: cell
      required property int index
      required property var modelData
      readonly property bool highlighted: people.currentIndex === index
      width: ListView.view.width - (people.scrollable ? Style.space(7) : 0)
      sourceComponent: modelData.header ? heading : modelData.connect ? setup : person

      Component {
        id: heading
        Rectangle {
          id: groupHeading
          readonly property string section: cell.modelData.section || ""
          readonly property string arrow: cell.modelData.collapsed ? "▸" : "▾"
          implicitHeight: Style.space(section ? 31 : 35)
          radius: Style.cornerRadius
          activeFocusOnTab: !directory.query
          Accessible.role: Accessible.Button
          Accessible.name: label.text
          Accessible.expandable: !directory.query
          Accessible.expanded: !cell.modelData.collapsed
          Accessible.onPressAction: directory.fold(cell.modelData)
          color: !directory.query && (activeFocus || over.hovered)
            ? Style.hoverFillFor(directory.app.ink, directory.app.accent) : "transparent"
          RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Style.space(groupHeading.section ? 15 : 5)
            anchors.rightMargin: Style.space(9)
            spacing: Style.space(9)
            Plain {
              visible: !groupHeading.section
              opacity: directory.query ? 0 : 1
              color: directory.app.wireBlue
              text: groupHeading.arrow
            }
            GroupIcon {
              visible: !!groupHeading.section
              section: groupHeading.section
              ink: directory.app.wireBlue
            }
            Plain {
              id: label
              text: groupHeading.section ? directory.labels[groupHeading.section] : cell.modelData.ns.toUpperCase()
              Layout.maximumWidth: parent.width * (groupHeading.section ? 0.8 : 0.65)
              font.pixelSize: Style.font.bodySmall
              font.bold: true
              color: groupHeading.section ? directory.app.muted : directory.app.wireBlue
            }
            Rectangle {
              Layout.fillWidth: true
              height: 1
              color: groupHeading.section ? "transparent" : Qt.alpha(directory.app.ink, 0.17)
            }
            Plain {
              visible: !groupHeading.section || groupHeading.section === "automatic"
              text: groupHeading.section ? I18n.formatNumber(cell.modelData.total)
                : directory.app.formatRatio(cell.modelData.online, cell.modelData.total)
              color: directory.app.muted
              font.pixelSize: Style.font.bodySmall
            }
            Plain {
              visible: !!groupHeading.section && !directory.query
              text: groupHeading.arrow
              color: directory.app.muted
              font.pixelSize: Style.font.bodySmall
            }
          }
          HoverHandler { id: over; cursorShape: directory.query ? Qt.ArrowCursor : Qt.PointingHandCursor }
          TapHandler { onTapped: directory.fold(cell.modelData) }
          Keys.onSpacePressed: directory.fold(cell.modelData)
          Keys.onReturnPressed: directory.fold(cell.modelData)
          Keys.onEnterPressed: directory.fold(cell.modelData)
        }
      }

      Component {
        id: setup
        Action {
          foreground: directory.app.wireBlue
          iconText: "+"
          text: directory.strings.t("connect")
          hasCursor: cell.highlighted
          leftAlign: true
          onClicked: directory.app.showPairing(cell.modelData.ns)
        }
      }

      Component {
        id: person
        AgentRow {
          app: directory.app
          strings: directory.strings
          entry: cell.modelData
          highlighted: cell.highlighted
        }
      }
    }
  }
}
