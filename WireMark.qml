import QtQuick

// Keep the full-color app icon at both bar and panel sizes.
Image {
  required property int size
  width: size
  height: size
  source: Qt.resolvedUrl("assets/suprowire.png")
  sourceSize: Qt.size(size * 3, size * 3)
  fillMode: Image.PreserveAspectFit
  mipmap: true
  smooth: true
}
