import QtQuick
import "."

Rectangle {
    property string key
    height: 22
    width: Math.max(22, keyText.implicitWidth + 12)
    radius: 5
    color: Theme.surfaceOverlay
    border.color: Theme.border
    Text {
        id: keyText
        anchors.centerIn: parent
        text: parent.key; color: Theme.textMuted
        font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.Medium
    }
}
