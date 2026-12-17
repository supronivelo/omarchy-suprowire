import QtQuick
import QtQuick.Shapes
import qs.Commons
import qs.Commons as Commons

Rectangle {
  id: badge
  required property var app
  required property string activity
  required property string label
  readonly property color ink: {
    // Theme warning colors can be too pale for small text on a light panel.
    const hue = activity === "working" ? app.wireBlue : activity === "idle" ? app.wireMint
      : activity === "sleeping" ? (app.lightPanel ? "#6748ad" : "#c0adff")
      : activity === "waiting" ? Commons.Color.warning : Commons.Color.urgent
    if (!app.lightPanel) return hue
    return Qt.darker(hue, activity === "waiting" ? 1.65 : activity === "problem" ? 1.28 : 1.08)
  }
  implicitWidth: caption.implicitWidth + Style.space(31)
  implicitHeight: Math.max(Style.space(20), caption.implicitHeight + Style.space(4))
  color: Qt.alpha(ink, 0.11)
  radius: Style.space(5)

  Item {
    id: icon
    anchors.left: parent.left
    anchors.leftMargin: Style.space(6)
    anchors.verticalCenter: parent.verticalCenter
    width: Style.space(13)
    height: width
    Shape {
      width: 24
      height: 24
      scale: parent.width / width
      transformOrigin: Item.TopLeft
      ShapePath {
        strokeColor: badge.ink
        strokeWidth: 2.2
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        joinStyle: ShapePath.RoundJoin
        PathSvg {
          path: {
            switch (badge.activity) {
              case "working": return "M2 12h5l3-9 4 18 3-9h5"
              case "idle": return "M4 13l5 5L20 6"
              case "sleeping": return "M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z"
              case "waiting": return "M3 4h18v13H11l-5 4v-4H3z M12 8v2 M12 13v.1"
              default: return "M12 3L22 20H2z M12 9v4 M12 16.5v.1"
            }
          }
        }
      }
    }
  }
  Plain {
    id: caption
    anchors.left: icon.right
    anchors.leftMargin: Style.space(5)
    anchors.right: parent.right
    anchors.rightMargin: Style.space(7)
    anchors.verticalCenter: parent.verticalCenter
    color: badge.ink
    text: badge.label
    font.pixelSize: Style.font.bodySmall
    font.bold: true
  }
}
