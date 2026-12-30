import QtQuick
import "."

Column {
    property string title
    property string description: ""
    spacing: 2
    Text {
        text: parent.title
        color: Theme.text
        font.family: Theme.displayFamily; font.pixelSize: Theme.sizeDisplay
    }
    Text {
        visible: text.length > 0
        width: parent.width
        text: parent.description
        color: Theme.textMuted
        wrapMode: Text.WordWrap
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
    }
}
