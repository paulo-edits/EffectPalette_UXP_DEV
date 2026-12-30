import QtQuick
import "."

// One command: name and category, its shortcut as keycaps (or the capture prompt), the enable
// switch once assigned, and a red or amber note underneath when there is one.
Rectangle {
    id: row
    required property int index
    required property string key
    required property string name
    required property string category
    required property string shortcut
    required property bool assigned
    required property bool shortcutEnabled
    required property string rowState
    required property string message

    readonly property bool capturing: shortcuts.capturingKey === key

    width: ListView.view ? ListView.view.width : 0
    height: message.length > 0 ? 50 : 38
    radius: Theme.radiusMd
    color: ListView.isCurrentItem && ListView.view.activeFocus ? Theme.surfaceOverlay
         : rowHover.containsMouse ? Qt.rgba(1, 1, 1, 0.03)
         : "transparent"

    Rectangle {
        visible: row.index > 0
        x: Theme.spaceMd; width: parent.width - 2 * Theme.spaceMd; height: 1
        color: Theme.borderSubtle
    }

    MouseArea {
        id: rowHover
        anchors.fill: parent
        hoverEnabled: true
        onClicked: {
            row.ListView.view.currentIndex = row.index
            row.ListView.view.forceActiveFocus()
        }
    }

    Column {
        anchors.left: parent.left; anchors.leftMargin: Theme.spaceMd
        anchors.right: trailing.left; anchors.rightMargin: Theme.spaceMd
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        Row {
            width: parent.width
            spacing: Theme.spaceSm
            Text {
                id: nameText
                width: Math.min(implicitWidth, parent.width - categoryText.width - parent.spacing)
                text: row.name; color: Theme.text; elide: Text.ElideRight
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
            }
            Text {
                id: categoryText
                anchors.baseline: nameText.baseline
                text: row.category; color: Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
            }
        }
        Text {
            objectName: "rowMessage"
            visible: row.message.length > 0
            width: parent.width
            text: row.message; elide: Text.ElideRight
            color: row.rowState === "error" ? Theme.danger : Theme.warning
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
    }

    Row {
        id: trailing
        anchors.right: parent.right; anchors.rightMargin: Theme.spaceMd
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.spaceMd

        Rectangle {
            objectName: "shortcutCell"
            width: 176; height: 28
            radius: Theme.radiusSm
            color: row.capturing ? Theme.surfaceOverlay : "transparent"
            border.color: row.capturing ? Theme.accent : (cellArea.containsMouse ? Theme.border : "transparent")

            Row {
                anchors.right: parent.right; anchors.rightMargin: Theme.spaceSm
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.spaceXs
                visible: !row.capturing && row.assigned
                opacity: row.shortcutEnabled ? 1 : 0.45
                Repeater {
                    model: row.shortcut.length > 0 ? row.shortcut.split("+") : []
                    delegate: Keycap { required property string modelData; key: modelData }
                }
            }
            Text {
                visible: !row.capturing && !row.assigned
                anchors.right: parent.right; anchors.rightMargin: Theme.spaceSm
                anchors.verticalCenter: parent.verticalCenter
                text: "—"; color: Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
            }
            Text {
                objectName: "capturePrompt"
                visible: row.capturing
                anchors.centerIn: parent
                text: i18n.t("shortcuts_press_keys") + i18n.retranslate
                color: Theme.accent
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeSmall
            }
            MouseArea {
                id: cellArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    row.ListView.view.currentIndex = row.index
                    shortcuts.begin_capture(row.key)
                }
            }
        }

        Item {
            width: 44; height: 22
            anchors.verticalCenter: parent.verticalCenter
            Switch {
                objectName: "enableSwitch"
                visible: row.assigned
                checked: row.shortcutEnabled
                onToggled: (on) => shortcuts.set_enabled(row.key, on)
            }
        }

        Item {
            width: 24; height: 24
            anchors.verticalCenter: parent.verticalCenter
            IconButton {
                objectName: "removeButton"
                visible: row.assigned
                tip: i18n.t("shortcuts_remove") + i18n.retranslate
                onClicked: shortcuts.clear_shortcut(row.key)
            }
        }
    }
}
