import QtQuick
import "."

// A text button on the app window's surfaces; `primary` gets the accent.
Rectangle {
    id: button
    property string text
    property bool primary: false
    signal clicked()

    implicitWidth: label.implicitWidth + 2 * Theme.spaceLg
    implicitHeight: 30
    width: implicitWidth
    height: implicitHeight
    radius: Theme.radiusSm + 1
    color: primary ? (area.containsMouse ? Qt.lighter(Theme.accent, 1.1) : Theme.accent)
                   : (area.containsMouse ? Theme.surfaceOverlay : Theme.surfaceRaised)
    border.color: primary ? Theme.accent : (activeFocus ? Theme.accent : Theme.border)
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: text

    Text {
        id: label
        anchors.centerIn: parent
        text: button.text
        color: button.primary ? "white" : Theme.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody; font.weight: Font.Medium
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
