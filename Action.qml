import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Button {
  focusable: true
  foreground: Commons.Color.popups.text
  opacity: enabled ? 1 : 0.48
}
