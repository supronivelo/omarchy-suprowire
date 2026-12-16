import QtQuick
import QtQuick.Shapes
import qs.Commons

Item {
  id: icon
  required property string section
  required property color ink
  implicitWidth: Style.space(18)
  implicitHeight: implicitWidth

  Shape {
    width: 24
    height: 24
    scale: parent.width / width
    transformOrigin: Item.TopLeft
    ShapePath {
      strokeColor: icon.ink
      strokeWidth: 1.85
      fillColor: "transparent"
      capStyle: ShapePath.RoundCap
      joinStyle: ShapePath.RoundJoin
      PathSvg {
        path: {
          switch (icon.section) {
            case "local": return "M4 5h16v12H4z M2 20h20"
            case "other": return "M2 4h20v13H2z M12 17v4 M8 21h8"
            case "team": return "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2"
            default: return "M4 7h16v13H4z M12 3v4 M2 12v4 M22 12v4 M9 12v2 M15 12v2"
          }
        }
      }
    }
  }
}
