import QtQuick
import "."

// Clean titled settings group on a subtle elevated surface.
Column {
    id: card
    property string title: ""
    default property alias rows: rowsColumn.data

    width: parent ? parent.width : 0
    spacing: Theme.spaceSm

    Text {
        visible: card.title.length > 0
        leftPadding: 2
        text: card.title
        color: Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.sizeCaption
        font.weight: Font.DemiBold
    }

    Rectangle {
        width: parent.width
        height: rowsColumn.implicitHeight
        radius: Theme.radiusLg
        color: Theme.surfaceRaised
        border.width: 1
        border.color: Theme.borderSubtle
        Column {
            id: rowsColumn
            width: parent.width
        }
    }
}
