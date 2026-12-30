import QtQuick
import "."

// Crisp studio mark: sky-tinted 4px tile with a 4-point sparkle icon.
Rectangle {
    width: 20; height: 20; radius: Theme.radiusSm
    color: Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.16)
    border.width: 1
    border.color: Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.45)

    Canvas {
        anchors.centerIn: parent
        width: 12; height: 12
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            ctx.strokeStyle = "" + Theme.accent
            ctx.lineWidth = 1.4
            ctx.lineJoin = "round"
            ctx.beginPath()
            ctx.moveTo(6, 1.2); ctx.lineTo(7.4, 4.6); ctx.lineTo(10.8, 6)
            ctx.lineTo(7.4, 7.4); ctx.lineTo(6, 10.8); ctx.lineTo(4.6, 7.4)
            ctx.lineTo(1.2, 6); ctx.lineTo(4.6, 4.6); ctx.closePath()
            ctx.stroke()
        }
    }
}
