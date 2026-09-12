import QtQuick
import "."

// A group of setting rows on a raised surface.
Rectangle {
    default property alias rows: rowsColumn.data
    width: parent ? parent.width : 0
    height: rowsColumn.implicitHeight
    radius: Theme.radiusMd
    color: Theme.surfaceRaised
    border.color: Theme.border
    Column { id: rowsColumn; width: parent.width }
}
