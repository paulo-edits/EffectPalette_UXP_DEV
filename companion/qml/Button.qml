import QtQuick
import "."

Rectangle {
    id: button
    property string text
    property bool primary: false
    signal clicked()

    implicitWidth: label.implicitWidth + 2 * Theme.spaceLg
    implicitHeight: 28
    width: implicitWidth
    height: implicitHeight
    radius: Theme.radiusMd
    color: primary ? (area.containsMouse ? Qt.lighter(Theme.accent, 1.1) : Theme.accent)
                   : (area.containsMouse ? Theme.surfaceOverlay : Theme.surfaceRaised)
    border.width: 1
    border.color: primary ? Theme.accent : (activeFocus ? Theme.accent : Theme.border)
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: text

    Text {
        id: label
        anchors.centerIn: parent
        text: button.text
        color: button.primary ? "#0B0C0F" : Theme.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody; font.weight: Font.DemiBold
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
    Keys.onReturnPressed: button.clicked()
    Keys.onSpacePressed: button.clicked()
}
