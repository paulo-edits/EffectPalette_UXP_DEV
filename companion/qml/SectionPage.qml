import QtQuick
import "."

// One section: its header, then its content in a column, scrolling when it is taller than
// the window.
Flickable {
    id: page
    property string title
    property string description
    default property alias content: body.data

    clip: true
    contentWidth: width
    contentHeight: column.implicitHeight + 2 * Theme.spaceXl
    boundsBehavior: Flickable.StopAtBounds

    Column {
        id: column
        x: Theme.spaceXl + Theme.spaceMd
        y: Theme.spaceXl
        width: page.width - 2 * x
        spacing: Theme.spaceLg
        SectionHeader { width: parent.width; title: page.title; description: page.description }
        Column { id: body; width: parent.width; spacing: Theme.spaceLg }
    }
}
