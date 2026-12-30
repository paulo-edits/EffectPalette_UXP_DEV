import QtQuick
import "."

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
                c.beginPath(); c.moveTo(1.5, 1.5); c.lineTo(8.5, 8.5)
                c.moveTo(8.5, 1.5); c.lineTo(1.5, 8.5); c.stroke()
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
