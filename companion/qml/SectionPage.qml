import QtQuick
import "."

// One section: its header, then its content in a column, scrolling when it is taller than
// the window. A section with its own scrolling list sets fillsHeight and gets the page's
// remaining height instead.
Flickable {
    id: page
    property string title
    property string description
    property bool fillsHeight: false
    default property alias content: body.data

    clip: true
    interactive: !fillsHeight
    contentWidth: width
    contentHeight: column.implicitHeight + 2 * Theme.spaceXl
    boundsBehavior: Flickable.StopAtBounds

    Column {
        id: column
        x: Theme.spaceXl + Theme.spaceMd
        y: Theme.spaceXl
        width: page.width - 2 * x
        spacing: Theme.spaceLg
        SectionHeader { id: header; width: parent.width; title: page.title; description: page.description }
        Column {
            id: body
            width: parent.width
            spacing: Theme.spaceLg
            height: page.fillsHeight
                    ? page.height - 2 * Theme.spaceXl - header.height - column.spacing
                    : implicitHeight
        }
    }
}
