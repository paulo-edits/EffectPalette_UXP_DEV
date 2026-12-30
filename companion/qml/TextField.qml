import QtQuick
import "."

Rectangle {
    id: field
    property alias text: input.text
    property string placeholder
    signal accepted()
    signal downPressed()
    function takeFocus() { input.forceActiveFocus() }

    implicitWidth: 220
    implicitHeight: 28
    radius: Theme.radiusMd
    color: Theme.surfaceRaised
    border.width: 1
    border.color: input.activeFocus ? Theme.accent : Theme.border

    TextInput {
        id: input
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceMd
        anchors.rightMargin: Theme.spaceMd
        verticalAlignment: TextInput.AlignVCenter
        color: Theme.text
        selectionColor: Theme.accent
        selectedTextColor: "#0B0C0F"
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
