import QtQuick
import QtQuick.Controls
import "."

// A themed dropdown over the Basic-style ComboBox.
ComboBox {
    id: control
    implicitWidth: 180
    implicitHeight: 30
    font.family: Theme.fontFamily
    font.pixelSize: Theme.sizeBody

    background: Rectangle {
        radius: Theme.radiusSm + 1
        color: Theme.surfaceOverlay
        border.color: control.activeFocus || control.popup.visible ? Theme.accent : Theme.border
    }
    contentItem: Text {
        leftPadding: Theme.spaceMd; rightPadding: 28
        text: control.displayText; color: Theme.text; font: control.font
        verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
    }
    indicator: Canvas {
        x: control.width - width - Theme.spaceMd
        y: (control.height - height) / 2
        width: 9; height: 5
        onPaint: {
            const c = getContext("2d")
            c.reset()
            c.strokeStyle = "" + Theme.textMuted
            c.lineWidth = 1.4
            c.beginPath(); c.moveTo(0.5, 0.5); c.lineTo(4.5, 4.5); c.lineTo(8.5, 0.5); c.stroke()
        }
    }
    delegate: ItemDelegate {
        required property var modelData
        required property int index
        width: control.width - 8
        highlighted: control.highlightedIndex === index
        contentItem: Text {
            text: control.textRole ? parent.modelData[control.textRole] : parent.modelData
            color: Theme.text; font: control.font; verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: Theme.radiusSm
            color: parent.highlighted ? Theme.surfaceOverlay : "transparent"
        }
    }
    popup: Popup {
        y: control.height + 4
        width: control.width
        padding: 4
        implicitHeight: contentItem.implicitHeight + 8
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
        }
        background: Rectangle {
            radius: Theme.radiusMd
            color: Theme.surfaceRaised
            border.color: Theme.border
        }
    }
}
