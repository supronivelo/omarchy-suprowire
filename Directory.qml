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
  readonly property string query: search.text.trim()
  readonly property var listing: Model.listing(app.book.groups, query, folded)
  spacing: Style.space(7)

  function reset() {
    search.clear()
    people.currentIndex = -1
    people.positionViewAtBeginning()
  }

  function focusSearch() {
    search.forceActiveFocus()
    search.selectAll()
  }

  function fold(entry) {
    if (query) return
    const next = Object.assign({}, folded)
    next[entry.foldKey || entry.ns] = !entry.collapsed
    folded = next
    search.forceActiveFocus()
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
    width: parent.width
    height: Math.min(contentHeight, Style.space(570),
      Math.max(Style.space(100), directory.availableHeight - search.height - directory.spacing))
    visible: count > 0
    model: directory.listing
    clip: true
    currentIndex: -1
    boundsBehavior: Flickable.StopAtBounds
    Controls.ScrollBar.vertical: Controls.ScrollBar {
      policy: people.contentHeight > people.height + 1 ? Controls.ScrollBar.AlwaysOn : Controls.ScrollBar.AsNeeded
    }

    delegate: Loader {
      id: cell
      required property int index
      required property var modelData
      readonly property bool highlighted: people.currentIndex === index
      width: ListView.view.width
      sourceComponent: modelData.header ? heading : modelData.connect ? setup : person

      Component {
        id: heading
        Rectangle {
          readonly property bool nested: !!cell.modelData.automatic
          id: groupHeading
          implicitHeight: Style.space(32)
          radius: Style.cornerRadius
          activeFocusOnTab: !directory.query
          color: !directory.query && (activeFocus || over.hovered)
            ? Style.hoverFillFor(directory.app.ink, directory.app.accent) : "transparent"
          RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Style.space(groupHeading.nested ? 22 : 5)
            anchors.rightMargin: Style.space(9)
            spacing: Style.space(8)
            Plain {
              color: groupHeading.nested ? directory.app.muted : directory.app.wireBlue
              text: cell.modelData.collapsed ? "▸" : "▾"
            }
            Plain {
              text: groupHeading.nested ? directory.strings.t("automaticSenders") : cell.modelData.ns.toUpperCase()
              Layout.maximumWidth: parent.width * (groupHeading.nested ? 0.8 : 0.65)
              font.pixelSize: Style.font.bodySmall
              font.bold: !groupHeading.nested
              color: groupHeading.nested ? directory.app.muted : directory.app.wireBlue
            }
            Rectangle {
              Layout.fillWidth: true
              height: 1
              color: Qt.alpha(directory.app.ink, 0.17)
            }
            Plain {
              text: groupHeading.nested ? I18n.formatNumber(cell.modelData.total)
                : I18n.formatNumber(cell.modelData.online) + "/" + I18n.formatNumber(cell.modelData.total)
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
