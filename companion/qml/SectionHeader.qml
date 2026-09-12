import QtQuick
import "."

Column {
    property string title
    property string description
    spacing: Theme.spaceXs
    Text {
        text: parent.title
        color: Theme.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeDisplay; font.bold: true
    }
    Text {
        width: parent.width
        text: parent.description
        color: Theme.textMuted
        wrapMode: Text.WordWrap
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
    }
}
