import QtQuick
import "."

// The alias target picker. It slides over the section instead of opening another window;
// Enter or a double-click picks, Esc closes.
Rectangle {
    id: panel
    readonly property bool open: aliases.pickerOpen
    function pickCurrent() { if (list.currentItem) aliases.pick(list.currentItem.query) }

    color: Theme.surface
    border.color: Theme.border
    radius: Theme.radiusMd
    opacity: open ? 1 : 0
    visible: opacity > 0
    x: open ? 0 : Theme.slideDistance * 2
    Behavior on opacity { enabled: Theme.animationsEnabled; NumberAnimation { duration: Theme.durBase } }
    Behavior on x { enabled: Theme.animationsEnabled; NumberAnimation { duration: Theme.durBase; easing.type: Theme.easeDecel } }

    onOpenChanged: if (open) { search.text = ""; list.currentIndex = 0; search.takeFocus() }
    Keys.onEscapePressed: aliases.close_picker()

    MouseArea { anchors.fill: parent }  // nothing under the panel takes clicks while it is open

    Row {
        id: header
        x: Theme.spaceLg; y: Theme.spaceLg
        width: parent.width - 2 * Theme.spaceLg
        spacing: Theme.spaceMd
        TextField {
            id: search
            objectName: "targetSearch"
            width: parent.width - kindSelect.width - closeButton.width - 2 * parent.spacing
            placeholder: i18n.t("aliases_target_search") + i18n.retranslate
            onTextChanged: aliases.set_picker_query(text)
            onAccepted: panel.pickCurrent()
            onDownPressed: list.forceActiveFocus()
        }
        Select {
            id: kindSelect
            objectName: "targetKind"
            width: 190
            model: aliases.kinds
            textRole: "label"
            currentIndex: aliases.kindIndex
            onActivated: (index) => {
                aliases.set_picker_kind(aliases.kinds[index].code)
                kindSelect.currentIndex = Qt.binding(() => aliases.kindIndex)
            }
        }
        IconButton {
            id: closeButton
            objectName: "closePicker"
            y: 4
            tip: i18n.t("aliases_close_picker") + i18n.retranslate
            onClicked: aliases.close_picker()
        }
    }

    ListView {
        id: list
        objectName: "targetList"
        x: Theme.spaceLg
        y: header.y + header.height + Theme.spaceMd
        width: parent.width - 2 * Theme.spaceLg
        height: parent.height - y - Theme.spaceLg
        clip: true
        model: aliases.targets
        keyNavigationEnabled: true
        highlightMoveDuration: 0
        boundsBehavior: Flickable.StopAtBounds
        delegate: Rectangle {
            required property int index
            required property string name
            required property string category
            required property string query
            width: ListView.view.width
            height: 34
            radius: Theme.radiusSm
            color: ListView.isCurrentItem ? Theme.surfaceOverlay : "transparent"
            Text {
                anchors.left: parent.left; anchors.leftMargin: Theme.spaceMd
                anchors.right: categoryText.left; anchors.rightMargin: Theme.spaceMd
                anchors.verticalCenter: parent.verticalCenter
                text: parent.name; color: Theme.text; elide: Text.ElideRight
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
            }
            Text {
                id: categoryText
                anchors.right: parent.right; anchors.rightMargin: Theme.spaceMd
                anchors.verticalCenter: parent.verticalCenter
                text: parent.category; color: Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
            }
            MouseArea {
                anchors.fill: parent
                onClicked: list.currentIndex = parent.index
                onDoubleClicked: aliases.pick(parent.query)
            }
        }
        Keys.onReturnPressed: panel.pickCurrent()
        Keys.onEnterPressed: panel.pickCurrent()
    }
}
