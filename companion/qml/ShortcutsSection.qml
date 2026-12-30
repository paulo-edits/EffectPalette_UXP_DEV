import QtQuick
import "."

Item {
    objectName: "shortcutsSection"
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0

    Row {
        id: filters
        width: parent.width
        spacing: Theme.spaceMd
        TextField {
            objectName: "shortcutSearch"
            width: parent.width - categorySelect.width - parent.spacing
            placeholder: i18n.t("shortcuts_search_placeholder") + i18n.retranslate
            text: shortcuts.query
            onTextChanged: shortcuts.set_query(text)
            onDownPressed: list.forceActiveFocus()
        }
        Select {
            id: categorySelect
            objectName: "shortcutCategory"
            width: 200
            model: shortcuts.categories
            textRole: "label"
            currentIndex: shortcuts.categoryIndex
            onActivated: (index) => {
                shortcuts.set_category(shortcuts.categories[index].code)
                // Activation broke the binding; restore it so a refresh shows up here.
                categorySelect.currentIndex = Qt.binding(() => shortcuts.categoryIndex)
            }
        }
    }

    Rectangle {
        y: filters.height + Theme.spaceMd
        width: parent.width
        height: parent.height - y - summary.height - Theme.spaceMd
        radius: Theme.radiusLg
        color: Theme.surfaceRaised
        border.width: 1
        border.color: Theme.borderSubtle

        ListView {
            id: list
            objectName: "shortcutList"
            anchors.fill: parent
            anchors.margins: Theme.spaceXs
            clip: true
            model: shortcuts.model
            boundsBehavior: Flickable.StopAtBounds
            keyNavigationEnabled: true
            highlightMoveDuration: 0
            delegate: ShortcutRow {}
            Keys.onReturnPressed: if (currentItem) shortcuts.begin_capture(currentItem.key)
            Keys.onEnterPressed: if (currentItem) shortcuts.begin_capture(currentItem.key)
        }
    }

    Text {
        id: summary
        objectName: "shortcutSummary"
        anchors.bottom: parent.bottom
        text: shortcuts.summary
        color: Theme.textFaint
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }
}
