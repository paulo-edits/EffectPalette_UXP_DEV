import QtQuick
import "."

ListView {
    id: list

    signal rowActivated(int index)
    signal rowClicked(int index)
    signal rowPinToggled(int index)

    clip: true
    topMargin: Theme.spaceSm
    bottomMargin: Theme.spaceSm
    boundsBehavior: Flickable.StopAtBounds
    cacheBuffer: metrics.rowHeight * 6
    highlightMoveDuration: Theme.animationsEnabled ? Theme.durFast : 0
    highlightResizeDuration: 0
    highlightFollowsCurrentItem: true

    highlightRangeMode: ListView.ApplyRange
    preferredHighlightBegin: metrics.rowHeight
    preferredHighlightEnd: height - metrics.rowHeight

    // Subtle colored selection highlight in the selected row's category hue + crisp left bar.
    highlight: Item {
        Rectangle {
            objectName: "selectionHighlight"
            x: Theme.spaceSm
            width: parent.width - 2 * Theme.spaceSm
            height: parent.height
            radius: Theme.radiusMd
            property color accent: list.currentItem ? list.currentItem.accent : Theme.accent
            Behavior on accent {
                enabled: Theme.animationsEnabled
                ColorAnimation { duration: Theme.durFast }
            }
            color: Theme.selectionTint(accent, 0.14)
            border.width: 1
            border.color: Theme.selectionTint(accent, 0.42)

            Rectangle {
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.topMargin: 5
                anchors.bottomMargin: 5
                width: 2.5
                radius: 1
                color: parent.accent
            }
        }
    }

    Rectangle {
        objectName: "listTopFade"
        parent: list
        z: 2
        opacity: list.atYBeginning ? 0 : 1
        Behavior on opacity {
            enabled: Theme.animationsEnabled
            NumberAnimation { duration: Theme.durFast }
        }
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 1
        anchors.rightMargin: 1
        height: Theme.spaceSm + 4
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.surface }
            GradientStop { position: 1.0; color: Qt.rgba(Theme.surface.r, Theme.surface.g, Theme.surface.b, 0) }
        }
    }

    Rectangle {
        objectName: "listBottomFade"
        parent: list
        z: 2
        opacity: list.atYEnd ? 0 : 1
        Behavior on opacity {
            enabled: Theme.animationsEnabled
            NumberAnimation { duration: Theme.durFast }
        }
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 1
        anchors.rightMargin: 1
        height: Theme.spaceSm + 4
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.rgba(Theme.surface.r, Theme.surface.g, Theme.surface.b, 0) }
            GradientStop { position: 1.0; color: Theme.surface }
        }
    }

    add: Transition {
        enabled: Theme.animationsEnabled
        NumberAnimation {
            property: "opacity"
            from: 0; to: 1
            duration: Theme.durBase
            easing.type: Theme.easeStandard
        }
    }

    displaced: Transition {
        enabled: Theme.animationsEnabled
        NumberAnimation {
            properties: "x,y"
            duration: Theme.durFast
            easing.type: Theme.easeStandard
        }
    }

    delegate: ResultRow {
        required property int index
        selected: index === list.currentIndex
        onClicked: list.rowClicked(index)
        onActivated: list.rowActivated(index)
        onPinToggled: list.rowPinToggled(index)
    }
}
