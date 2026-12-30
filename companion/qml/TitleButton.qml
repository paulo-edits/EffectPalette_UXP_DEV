import QtQuick
import "."

Rectangle {
    id: button
    property string glyph: "close"
    property bool danger: false
    property bool externalHover: false
    signal clicked()

    width: 46; height: parent ? parent.height : 40
    readonly property bool hot: area.containsMouse || externalHover
    color: hot ? (danger ? "#C42B1C" : Theme.surfaceOverlay) : "transparent"

    Behavior on color {
        enabled: Theme.animationsEnabled
        ColorAnimation { duration: Theme.durFast }
    }

    Canvas {
        id: mark
        anchors.centerIn: parent
        width: 10; height: 10
        property color tint: button.hot && button.danger ? "white" : Theme.textMuted
        onTintChanged: requestPaint()
        Connections { target: button; function onGlyphChanged() { mark.requestPaint() } }
        onPaint: {
            const c = getContext("2d")
            c.reset()
            c.strokeStyle = "" + tint
            c.lineWidth = 1.1
            if (button.glyph === "min") {
                c.beginPath(); c.moveTo(0, 5.5); c.lineTo(10, 5.5); c.stroke()
            } else if (button.glyph === "max") {
                c.strokeRect(0.5, 0.5, 9, 9)
            } else if (button.glyph === "restore") {
                c.strokeRect(0.5, 2.5, 7, 7)
                c.beginPath(); c.moveTo(2.5, 2.5); c.lineTo(2.5, 0.5); c.lineTo(9.5, 0.5)
                c.lineTo(9.5, 7.5); c.lineTo(7.5, 7.5); c.stroke()
            } else {
                c.beginPath(); c.moveTo(0.5, 0.5); c.lineTo(9.5, 9.5)
                c.moveTo(9.5, 0.5); c.lineTo(0.5, 9.5); c.stroke()
            }
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        onClicked: button.clicked()
    }
}
