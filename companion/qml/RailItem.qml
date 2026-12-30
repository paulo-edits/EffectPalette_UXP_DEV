import QtQuick
import "."

// Compact top-bar navigation tab: crisp geometric icon + label.
Rectangle {
    id: item
    property string kind
    property string label
    property bool active: false
    signal clicked()

    width: row.implicitWidth + 18
    height: 26
    radius: Theme.radiusMd
    color: active ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.14)
         : area.containsMouse ? Theme.surfaceOverlay : "transparent"
    border.width: 1
    border.color: active ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.32) : "transparent"

    Behavior on color {
        enabled: Theme.animationsEnabled
        ColorAnimation { duration: Theme.durFast }
    }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 6

        AppIcon {
            anchors.verticalCenter: parent.verticalCenter
            kind: item.kind
            tint: item.active ? Theme.accent : Theme.textMuted
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: item.label
            color: item.active ? Theme.text : Theme.textMuted
            font.family: item.active ? Theme.displayFamily : Theme.fontFamily
            font.pixelSize: Theme.sizeBody
            font.weight: item.active ? Font.Normal : Font.Medium
        }
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: item.clicked()
    }
}
