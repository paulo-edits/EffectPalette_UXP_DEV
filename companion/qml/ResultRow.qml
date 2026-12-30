import QtQuick
import "."

Item {
    id: row

    required property string title
    required property string subtitle
    required property string typeLabel
    required property string iconKind
    required property string accentKind
    required property var accentColor
    required property bool isFavorite
    required property bool selected
    required property var matchRanges
    required property bool isPinned
    required property string shortcutHint

    signal clicked()
    signal activated()
    signal pinToggled()

    function escapeHtml(text) {
        return ("" + text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;")
    }

    function highlightedTitle(plain, ranges, highlightColor) {
        const source = "" + plain
        if (!ranges || ranges.length === 0)
            return escapeHtml(source)
        let out = ""
        let cursor = 0
        for (let i = 0; i < ranges.length; ++i) {
            const pair = ranges[i]
            if (!pair || pair.length < 2)
                continue
            const s = Math.max(cursor, Math.min(source.length, pair[0]))
            const e = Math.max(s, Math.min(source.length, pair[1]))
            if (s > cursor)
                out += escapeHtml(source.slice(cursor, s))
            if (e > s)
                out += "<font color=\"" + highlightColor + "\"><b>" + escapeHtml(source.slice(s, e)) + "</b></font>"
            cursor = e
        }
        if (cursor < source.length)
            out += escapeHtml(source.slice(cursor))
        return out
    }

    readonly property color accent: accentColor ? accentColor : metrics.accentFor(accentKind)
    readonly property bool twoLine: metrics.rowHeight >= 40

    height: metrics.rowHeight
    width: ListView.view ? ListView.view.width : 0

    Rectangle {
        id: surface
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceSm
        anchors.rightMargin: Theme.spaceSm
        anchors.topMargin: 1
        anchors.bottomMargin: 1
        radius: Theme.radiusMd
        color: hoverArea.containsMouse && !row.selected
               ? Qt.rgba(row.accent.r, row.accent.g, row.accent.b, 0.08)
               : "transparent"

        Behavior on color {
            enabled: Theme.animationsEnabled
            ColorAnimation { duration: Theme.durFast }
        }

        Row {
            anchors.fill: parent
            anchors.leftMargin: Theme.spaceMd
            anchors.rightMargin: Theme.spaceMd
            spacing: Theme.spaceMd

            // Crisp tinted 22x22 icon tile with real geometric Canvas line icon.
            Rectangle {
                id: iconTile
                width: 22; height: 22
                radius: Theme.radiusSm
                anchors.verticalCenter: parent.verticalCenter
                color: Qt.rgba(row.accent.r, row.accent.g, row.accent.b, row.selected ? 0.22 : 0.12)

                Canvas {
                    id: icon
                    objectName: "rowIcon"
                    anchors.centerIn: parent
                    width: 14; height: 14

                    readonly property var glyphs: ["fx", "audio", "transition", "preset",
                                                   "project", "sequence", "image", "favorite",
                                                   "layers", "label"]
                    readonly property string glyph: glyphs.indexOf(row.iconKind) >= 0 ? row.iconKind : "fx"
                    property color tint: row.accent

                    onGlyphChanged: requestPaint()
                    onTintChanged: requestPaint()

                    onPaint: {
                        const ctx = getContext("2d")
                        ctx.reset()
                        const col = "" + tint
                        ctx.strokeStyle = col
                        ctx.fillStyle = col
                        ctx.lineWidth = 1.4
                        ctx.lineCap = "round"
                        ctx.lineJoin = "round"
                        switch (glyph) {
                        case "fx":
                            // 4-point sparkle icon for Video FX
                            ctx.beginPath()
                            ctx.moveTo(7, 1.5); ctx.lineTo(8.5, 5.5); ctx.lineTo(12.5, 7)
                            ctx.lineTo(8.5, 8.5); ctx.lineTo(7, 12.5); ctx.lineTo(5.5, 8.5)
                            ctx.lineTo(1.5, 7); ctx.lineTo(5.5, 5.5); ctx.closePath()
                            ctx.stroke()
                            break
                        case "audio": {
                            const bars = [4, 8.5, 11, 6.5, 9]
                            for (let i = 0; i < bars.length; ++i) {
                                const x = 2 + i * 2.5
                                ctx.beginPath(); ctx.moveTo(x, 7 - bars[i] / 2); ctx.lineTo(x, 7 + bars[i] / 2); ctx.stroke()
                            }
                            break
                        }
                        case "transition":
                            ctx.strokeRect(1.5, 2.2, 6.8, 6.2)
                            ctx.strokeRect(5.7, 5.6, 6.8, 6.2)
                            break
                        case "preset": {
                            const knobs = [4.5, 9.5, 6]
                            for (let i = 0; i < 3; ++i) {
                                const y = 3 + i * 4
                                ctx.beginPath(); ctx.moveTo(1.5, y); ctx.lineTo(12.5, y); ctx.stroke()
                                ctx.beginPath(); ctx.arc(knobs[i], y, 1.6, 0, Math.PI * 2); ctx.fill()
                            }
                            break
                        }
                        case "project":
                            ctx.strokeRect(1.8, 2.6, 10.4, 8.8)
                            ctx.beginPath(); ctx.moveTo(4.4, 2.6); ctx.lineTo(4.4, 11.4); ctx.stroke()
                            ctx.beginPath(); ctx.moveTo(9.6, 2.6); ctx.lineTo(9.6, 11.4); ctx.stroke()
                            ctx.beginPath(); ctx.moveTo(1.8, 7); ctx.lineTo(4.4, 7); ctx.stroke()
                            ctx.beginPath(); ctx.moveTo(9.6, 7); ctx.lineTo(12.2, 7); ctx.stroke()
                            break
                        case "sequence":
                            // Staggered timeline tracks icon for Premiere Sequences / Nests
                            ctx.fillRect(1.5, 2.4, 6.2, 2.1)
                            ctx.fillRect(4.5, 6.0, 8.0, 2.1)
                            ctx.fillRect(2.2, 9.6, 6.8, 2.1)
                            break
                        case "image":
                            // Crisp photo frame + mountain + sun dot for still images
                            ctx.strokeRect(1.8, 2.4, 10.4, 9.2)
                            ctx.beginPath(); ctx.arc(4.8, 5.2, 1.1, 0, Math.PI * 2); ctx.fill()
                            ctx.beginPath()
                            ctx.moveTo(2.4, 10.8); ctx.lineTo(5.6, 7.6); ctx.lineTo(7.6, 9.4)
                            ctx.lineTo(9.6, 6.8); ctx.lineTo(11.8, 10.8)
                            ctx.stroke()
                            break
                        case "favorite": {
                            ctx.beginPath()
                            for (let i = 0; i < 10; ++i) {
                                const radius = i % 2 === 0 ? 5.6 : 2.4
                                const angle = -Math.PI / 2 + i * Math.PI / 5
                                const x = 7 + radius * Math.cos(angle)
                                const y = 7.4 + radius * Math.sin(angle)
                                if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y)
                            }
                            ctx.closePath(); ctx.stroke()
                            break
                        }
                        case "layers":
                            ctx.beginPath(); ctx.moveTo(1.8, 5); ctx.lineTo(7, 2.2); ctx.lineTo(12.2, 5); ctx.lineTo(7, 7.8); ctx.closePath(); ctx.stroke()
                            ctx.beginPath(); ctx.moveTo(1.8, 8); ctx.lineTo(7, 10.8); ctx.lineTo(12.2, 8); ctx.stroke()
                            ctx.beginPath(); ctx.moveTo(1.8, 10.8); ctx.lineTo(7, 13.2); ctx.lineTo(12.2, 10.8); ctx.stroke()
                            break
                        case "label":
                            ctx.beginPath(); ctx.arc(7, 7, 4.2, 0, Math.PI * 2); ctx.fill()
                            break
                        }
                    }
                }
            }

            // Title (Cal Sans) + subtitle (Google Sans Flex)
            Item {
                anchors.verticalCenter: parent.verticalCenter
                width: Math.max(40, parent.width - iconTile.width - trailingRow.width - Theme.spaceMd * 2)
                height: parent.height

                Row {
                    visible: !row.twoLine
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width
                    spacing: Theme.spaceSm + 2

                    Text {
                        id: inlineTitle
                        objectName: row.twoLine ? "" : "rowTitle"
                        width: Math.min(implicitWidth, parent.width)
                        textFormat: Text.StyledText
                        text: row.highlightedTitle(row.title, row.matchRanges, "" + Qt.lighter(row.accent, 1.15))
                        color: row.selected ? Theme.text : "#DDE1E8"
                        font.family: Theme.displayFamily
                        font.pixelSize: Theme.sizeBody + 1
                        elide: Text.ElideRight
                    }
                    Text {
                        objectName: row.twoLine ? "" : "rowSubtitle"
                        anchors.baseline: inlineTitle.baseline
                        width: Math.max(0, parent.width - inlineTitle.width - parent.spacing)
                        visible: width > 32
                        text: row.selected && row.iconKind === "transition"
                              ? (row.subtitle.length > 0 ? row.subtitle + " · " : "") + i18n.t("transition_modifiers_hint") + i18n.retranslate
                              : row.subtitle
                        color: row.selected ? Theme.textMuted : Theme.textFaint
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.sizeCaption
                        elide: Text.ElideRight
                    }
                }

                Column {
                    visible: row.twoLine
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width
                    spacing: 1

                    Text {
                        objectName: row.twoLine ? "rowTitle" : ""
                        width: parent.width
                        textFormat: Text.StyledText
                        text: row.highlightedTitle(row.title, row.matchRanges, "" + Qt.lighter(row.accent, 1.15))
                        color: row.selected ? Theme.text : "#DDE1E8"
                        font.family: Theme.displayFamily
                        font.pixelSize: Theme.sizeBody + 1
                        elide: Text.ElideRight
                    }
                    Text {
                        objectName: row.twoLine ? "rowSubtitle" : ""
                        width: parent.width
                        visible: text.length > 0
                        text: row.selected && row.iconKind === "transition"
                              ? (row.subtitle.length > 0 ? row.subtitle + " · " : "") + i18n.t("transition_modifiers_hint") + i18n.retranslate
                              : row.subtitle
                        color: row.selected ? Theme.textMuted : Theme.textFaint
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.sizeCaption
                        elide: Text.ElideRight
                    }
                }
            }

            Row {
                id: trailingRow
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.spaceXs

                Rectangle {
                    id: shortcutPill
                    objectName: "shortcutHintPill"
                    anchors.verticalCenter: parent.verticalCenter
                    visible: row.shortcutHint.length > 0
                    width: visible ? shortcutLabel.implicitWidth + 10 : 0
                    height: 18
                    radius: Theme.radiusSm
                    color: row.selected ? Qt.rgba(0, 0, 0, 0.25) : Theme.surfaceRaised
                    border.width: 1
                    border.color: row.selected ? Qt.rgba(1, 1, 1, 0.14) : Theme.border

                    Text {
                        id: shortcutLabel
                        anchors.centerIn: parent
                        text: row.shortcutHint
                        color: row.selected ? Theme.text : Theme.textMuted
                        font.family: Theme.fontFamily
                        font.pixelSize: 10
                        font.weight: Font.Medium
                    }
                }

                Rectangle {
                    id: pinButton
                    objectName: "pinButton"
                    anchors.verticalCenter: parent.verticalCenter
                    visible: row.isPinned || hoverArea.containsMouse || pinArea.containsMouse
                    width: visible ? 20 : 0
                    height: 20
                    radius: Theme.radiusSm
                    color: pinArea.containsMouse ? Theme.surfaceOverlay : "transparent"

                    Canvas {
                        anchors.centerIn: parent
                        width: 12; height: 12
                        property bool active: row.isPinned
                        onActiveChanged: requestPaint()
                        onPaint: {
                            const c = getContext("2d")
                            c.reset()
                            const col = row.isPinned ? ("" + row.accent) : ("" + Theme.textFaint)
                            c.strokeStyle = col
                            c.fillStyle = col
                            c.lineWidth = 1.3
                            c.lineCap = "round"
                            c.lineJoin = "round"
                            c.beginPath()
                            c.moveTo(4, 2); c.lineTo(8, 2); c.lineTo(7.5, 5.5); c.lineTo(9.5, 7.2)
                            c.lineTo(2.5, 7.2); c.lineTo(4.5, 5.5); c.closePath()
                            if (row.isPinned) c.fill()
                            c.stroke()
                            c.beginPath(); c.moveTo(6, 7.2); c.lineTo(6, 10.8); c.stroke()
                        }
                    }

                    MouseArea {
                        id: pinArea
                        z: 3
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: (mouse) => {
                            mouse.accepted = true
                            row.pinToggled()
                        }
                    }
                }
            }
        }
    }

    MouseArea {
        id: hoverArea
        z: -1
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: row.clicked()
        onDoubleClicked: row.activated()
    }
}
