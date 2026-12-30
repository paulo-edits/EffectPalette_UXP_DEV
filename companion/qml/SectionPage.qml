import QtQuick
import "."

// Centered max-width content column (680px max) so controls never drift 900px away from
// their labels when the window is resized or maximized.
Flickable {
    id: page
    property string title
    property string description
    property bool fillsHeight: false
    default property alias content: body.data

    clip: true
    interactive: !fillsHeight
    contentWidth: width
    contentHeight: column.implicitHeight + Theme.spaceXl * 2
    boundsBehavior: Flickable.StopAtBounds

    Column {
        id: column
        anchors.horizontalCenter: parent.horizontalCenter
        y: Theme.spaceLg
        width: Math.min(page.width - 48, 680)
        spacing: Theme.spaceLg
        SectionHeader { id: header; width: parent.width; title: page.title; description: page.description }
        Column {
            id: body
            width: parent.width
            spacing: Theme.spaceLg
            height: page.fillsHeight
                    ? page.height - Theme.spaceLg * 2 - header.height - column.spacing
                    : implicitHeight
        }
    }
}
