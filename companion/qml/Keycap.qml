import QtQuick
import "."

Rectangle {
    property string key
    height: 22
    width: Math.max(22, keyText.implicitWidth + 12)
    radius: Theme.radiusSm
    color: Theme.surfaceRaised
    border.width: 1
    border.color: Theme.border
    Text {
        id: keyText
        anchors.centerIn: parent
        text: parent.key
        color: Theme.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeSmall; font.weight: Font.Medium
    }
}
