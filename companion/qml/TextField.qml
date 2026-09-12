import QtQuick
import "."

// A single-line text box on the app window's surfaces.
Rectangle {
    id: field
    property alias text: input.text
    property string placeholder
    signal accepted()
    signal downPressed()
    function takeFocus() { input.forceActiveFocus() }

    implicitWidth: 240
    implicitHeight: 32
    radius: Theme.radiusSm + 1
    color: Theme.surfaceOverlay
    border.color: input.activeFocus ? Theme.accent : Theme.border

    TextInput {
        id: input
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceMd
        anchors.rightMargin: Theme.spaceMd
        verticalAlignment: TextInput.AlignVCenter
        color: Theme.text
        selectionColor: Theme.accent
        font.family: Theme.fontFamily
        font.pixelSize: Theme.sizeBody
        clip: true
        onAccepted: field.accepted()
        Keys.onDownPressed: field.downPressed()
    }
    Text {
        anchors.fill: input
        verticalAlignment: Text.AlignVCenter
        visible: input.text.length === 0
        text: field.placeholder
        color: Theme.textFaint
        elide: Text.ElideRight
        font: input.font
    }
}
