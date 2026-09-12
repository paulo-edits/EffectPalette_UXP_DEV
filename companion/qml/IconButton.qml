import QtQuick
import "."

// A small borderless button with a drawn glyph ("remove" is an x). Only hover gives it a surface.
Rectangle {
    id: button
    property string glyph: "remove"
    property string tip: ""
    signal clicked()

    width: 24; height: 24
    radius: Theme.radiusSm
    color: area.containsMouse ? Theme.surfaceOverlay : "transparent"
    Accessible.role: Accessible.Button
    Accessible.name: tip

    Canvas {
        anchors.centerIn: parent
        width: 10; height: 10
        property color ink: area.containsMouse ? Theme.danger : Theme.textMuted
        onInkChanged: requestPaint()
        onPaint: {
            const c = getContext("2d")
            c.reset()
            c.strokeStyle = "" + ink
            c.lineWidth = 1.5
            c.lineCap = "round"
            if (button.glyph === "remove") {
                c.beginPath(); c.moveTo(1, 1); c.lineTo(9, 9); c.moveTo(9, 1); c.lineTo(1, 9); c.stroke()
            }
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
}
