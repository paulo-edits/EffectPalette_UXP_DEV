import QtQuick
import QtQuick.Controls
import "."

ComboBox {
    id: control
    implicitWidth: 186
    implicitHeight: 28
    font.family: Theme.fontFamily
    font.pixelSize: Theme.sizeBody

    background: Rectangle {
        radius: Theme.radiusMd
        color: Theme.surfaceRaised
        border.width: 1
        border.color: control.activeFocus || control.popup.visible ? Theme.accent : Theme.border
    }
    contentItem: Text {
        leftPadding: Theme.spaceMd; rightPadding: 24
        text: control.displayText; color: Theme.text; font: control.font
        verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
    }
    indicator: Canvas {
        x: control.width - width - Theme.spaceMd
        y: (control.height - height) / 2
        width: 8; height: 5
        onPaint: {
            const c = getContext("2d")
            c.reset()
            c.strokeStyle = "" + Theme.textMuted
            c.lineWidth = 1.4
            c.lineCap = "round"
            c.lineJoin = "round"
            c.beginPath(); c.moveTo(0.8, 0.8); c.lineTo(4, 4); c.lineTo(7.2, 0.8); c.stroke()
        }
    }
    delegate: ItemDelegate {
        required property var modelData
        required property int index
        width: control.width - 6
        height: 28
        highlighted: control.highlightedIndex === index
        contentItem: Text {
            text: control.textRole ? parent.modelData[control.textRole] : parent.modelData
            color: parent.highlighted ? Theme.text : Theme.textMuted
            font.family: control.font.family
            font.pixelSize: control.font.pixelSize
            font.weight: parent.highlighted ? Font.DemiBold : Font.Normal
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: Theme.radiusSm
            color: parent.highlighted ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.16) : "transparent"
        }
    }
    popup: Popup {
        y: control.height + 4
        width: control.width
        padding: 3
        implicitHeight: contentItem.implicitHeight + 6
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
        }
        background: Rectangle {
            radius: Theme.radiusMd
            color: Theme.surfaceRaised
            border.width: 1
            border.color: Theme.border
        }
    }
}
