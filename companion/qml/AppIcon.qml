import QtQuick
import "."

// Line icons for the app window's sections, drawn in place (no icon font or asset).
Canvas {
    id: icon
    property string kind: "general"
    property color tint: Theme.textMuted
    width: 18; height: 18
    onTintChanged: requestPaint()
    onKindChanged: requestPaint()
    onPaint: {
        const c = getContext("2d")
        c.reset()
        c.strokeStyle = "" + tint
        c.fillStyle = "" + tint
        c.lineWidth = 1.6; c.lineCap = "round"; c.lineJoin = "round"
        if (kind === "general") {
            const knobs = [6, 12, 8]
            for (let i = 0; i < 3; ++i) {
                const y = 4 + i * 5
                c.beginPath(); c.moveTo(2, y); c.lineTo(16, y); c.stroke()
                c.beginPath(); c.arc(knobs[i], y, 2.1, 0, Math.PI * 2); c.fill()
            }
        } else if (kind === "shortcuts") {
            c.strokeRect(1.8, 4.5, 14.4, 9.5)
            for (let i = 0; i < 4; ++i) c.fillRect(4 + i * 3, 7, 1.6, 1.6)
            c.beginPath(); c.moveTo(6, 11.5); c.lineTo(12, 11.5); c.stroke()
        } else if (kind === "aliases") {
            c.beginPath(); c.moveTo(2.5, 9); c.lineTo(8, 3.5); c.lineTo(15.5, 3.5)
            c.lineTo(15.5, 14.5); c.lineTo(8, 14.5); c.closePath(); c.stroke()
            c.beginPath(); c.arc(11.5, 9, 1.5, 0, Math.PI * 2); c.fill()
        } else if (kind === "combos") {
            c.beginPath(); c.moveTo(2, 6); c.lineTo(9, 2.5); c.lineTo(16, 6); c.lineTo(9, 9.5); c.closePath(); c.stroke()
            c.beginPath(); c.moveTo(2, 9.5); c.lineTo(9, 13); c.lineTo(16, 9.5); c.stroke()
            c.beginPath(); c.moveTo(2, 13); c.lineTo(9, 16.5); c.lineTo(16, 13); c.stroke()
        } else {
            c.beginPath(); c.moveTo(1.5, 9.5); c.lineTo(5, 9.5); c.lineTo(7, 4)
            c.lineTo(10.5, 15); c.lineTo(12.5, 9.5); c.lineTo(16.5, 9.5); c.stroke()
        }
    }
}
