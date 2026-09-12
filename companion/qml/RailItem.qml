import QtQuick
import "."

// One section in the rail: its icon with the name underneath, so no hover is needed.
Rectangle {
    id: item
    property string kind
    property string label
    property bool active: false
    signal clicked()

    width: 64; height: 54; radius: Theme.radiusSm + 2
    color: active ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.16)
         : area.containsMouse ? Theme.surfaceOverlay : "transparent"

    Behavior on color {
        enabled: Theme.animationsEnabled
        ColorAnimation { duration: Theme.durFast }
    }

    AppIcon {
        kind: item.kind
        tint: item.active ? "#B9BCFA" : Theme.textMuted
        anchors.horizontalCenter: parent.horizontalCenter
        y: 9
    }
    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 31
        text: item.label
        color: item.active ? Theme.text : Theme.textMuted
        font.family: Theme.fontFamily; font.pixelSize: 10; font.weight: Font.Medium
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: item.clicked()
    }
}
