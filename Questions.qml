import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import qs.Commons
import qs.Commons as Commons

// Reads the local CLI queue independently of the network directory. Opening a chat
// is navigation only. The client owns notifications and the lifecycle of a question.
Column {
  id: queue
  required property var app
  required property var strings
  readonly property bool showing: app.opened && app.overview && !app.locked && !app.updateRequired
  readonly property int period: Math.max(0, Math.min(3600, Number(app.setting("attentionSeconds", 10)) || 0))
  property int count: 0
  property var questions: []
  property int epoch: 0
  property bool unavailable: false
  property bool openFailed: false
  property string manualId: ""
  readonly property string title: strings.t("pending").arg(I18n.formatNumber(count))
  readonly property bool hasContent: questions.length > 0 || unavailable || openFailed
  spacing: Style.space(6)

  function refresh() {
    if (app.locked || listJob.running) return
    listJob.epoch = epoch
    listJob.start(["questions", showing ? "list" : "count"])
  }

  function openChat(id) {
    if (!showing || openJob.running || !questions.some(q => q.id === id)) return
    openFailed = false
    manualId = ""
    openJob.epoch = epoch
    openJob.questionId = id
    openJob.start(["questions", "open", id])
  }

  function showHint() {
    const index = questions.findIndex(q => q.id === manualId)
    if (!showing || index < 0) return
    cards.forceLayout()
    cards.positionViewAtIndex(index, ListView.Contain)
  }

  onShowingChanged: {
    epoch++
    if (showing) {
      refresh()
    } else {
      questions = []
      manualId = ""
      openFailed = false
    }
  }

  function lock() {
    epoch++
    count = 0
    unavailable = false
    questions = []
    manualId = ""
    openFailed = false
  }

  // An older client gets no polls. The directory refresh notices an update.
  Timer {
    running: !queue.app.locked && queue.period > 0 && !queue.app.updateRequired
    repeat: true
    triggeredOnStart: true
    interval: Math.max(5, queue.period) * 1000
    onTriggered: queue.refresh()
  }

  Request {
    id: listJob
    property int epoch
    onResult: function(data) {
      if (queue.app.locked) return
      if (epoch !== queue.epoch) {
        // A count-only request may still be in flight when the user opens the panel.
        if (queue.showing || queue.period > 0) Qt.callLater(queue.refresh)
        return
      }
      queue.app.noticeClient(data)
      queue.unavailable = !data.ok && !queue.app.updateRequired
      if (!data.ok) {
        // An older client has no questions for this panel.
        if (queue.app.updateRequired) queue.lock()
        return
      }
      queue.count = data.count
      if (queue.showing && JSON.stringify(data.questions) !== JSON.stringify(queue.questions)) {
        queue.questions = data.questions
        if (!data.questions.some(q => q.id === queue.manualId)) queue.manualId = ""
      }
    }
  }

  Request {
    id: openJob
    property int epoch
    property string questionId
    onResult: function(data) {
      queue.app.noticeClient(data)
      if (!queue.showing || epoch !== queue.epoch) return
      if (data.ok && data.opened) {
        queue.app.close()
        return
      }
      queue.openFailed = !data.ok
      if (data.ok) {
        queue.manualId = questionId
        Qt.callLater(queue.showHint)
      }
      queue.refresh()
    }
  }

  Plain {
    width: parent.width
    visible: queue.questions.length > 0
    text: queue.title
    color: queue.app.wireBlue
    font.bold: true
  }
  Plain {
    width: parent.width
    visible: queue.unavailable || queue.openFailed
    text: queue.strings.t(queue.unavailable ? "error.questions" : "error.openChat")
    color: Commons.Color.warning
    wrapMode: Text.Wrap
  }

  ListView {
    id: cards
    readonly property bool scrollable: contentHeight > height + 1
    visible: count > 0
    width: parent.width
    height: Math.min(contentHeight, Style.space(230))
    model: queue.questions
    clip: true
    spacing: Style.space(6)
    boundsBehavior: Flickable.StopAtBounds
    Controls.ScrollBar.vertical: Controls.ScrollBar {
      policy: cards.scrollable ? Controls.ScrollBar.AlwaysOn : Controls.ScrollBar.AsNeeded
    }

    delegate: Rectangle {
      id: card
      required property var modelData
      required property int index
      readonly property string clientName: modelData.client === "codex" ? "Codex" : "Claude Code"
      width: cards.width - (cards.scrollable ? Style.space(7) : 0)
      height: detail.implicitHeight + Style.space(12)
      radius: Style.cornerRadius
      color: Qt.alpha(queue.app.wireBlue, 0.09)

      ColumnLayout {
        id: detail
        anchors.centerIn: parent
        width: parent.width - Style.space(20)
        spacing: Style.space(3)

        RowLayout {
          Layout.fillWidth: true
          Plain {
            Layout.fillWidth: true
            text: card.modelData.agent
            font.bold: true
            font.pixelSize: Style.font.bodySmall
            color: queue.app.wireBlue
          }
          Plain {
            text: new Date(card.modelData.created_at).toLocaleString(Qt.locale(I18n.formatLocale), Locale.ShortFormat)
            font.pixelSize: Style.font.bodySmall
            color: queue.app.muted
          }
        }
        Plain {
          Layout.fillWidth: true
          text: card.modelData.question
          wrapMode: Text.Wrap
          maximumLineCount: 3
        }
        RowLayout {
          Layout.fillWidth: true
          Plain {
            Layout.fillWidth: true
            text: card.clientName + (card.modelData.project ? " · " + card.modelData.project : "")
            font.pixelSize: Style.font.bodySmall
            color: queue.app.muted
          }
          Action {
            foreground: queue.app.wireMint
            text: queue.strings.t("openChat")
            iconText: "↗"
            enabled: !openJob.running
            onActiveFocusChanged: if (activeFocus) cards.positionViewAtIndex(card.index, ListView.Contain)
            onClicked: queue.openChat(card.modelData.id)
          }
        }
        Plain {
          Layout.fillWidth: true
          visible: queue.manualId === card.modelData.id
          text: queue.strings.t("manualChat").arg(card.clientName)
          wrapMode: Text.Wrap
          color: queue.app.muted
          font.pixelSize: Style.font.bodySmall
        }
      }
    }
  }
}
