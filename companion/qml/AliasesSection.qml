import QtQuick
import "."

Item {
    objectName: "aliasesSection"
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0

    Row {
        id: toolbar
        width: parent.width
        spacing: Theme.spaceMd
        Button {
            id: addButton
            objectName: "addAliasButton"
            primary: true
            text: i18n.t("aliases_add") + i18n.retranslate
            onClicked: aliases.add_alias()
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - addButton.width - parent.spacing
            wrapMode: Text.WordWrap
            text: i18n.t("aliases_hint") + i18n.retranslate
            color: Theme.textFaint
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
    }

    Rectangle {
        y: toolbar.height + Theme.spaceMd
        width: parent.width
        height: parent.height - y - summary.height - Theme.spaceMd
        radius: Theme.radiusMd
        color: Theme.surfaceRaised
        border.color: Theme.border

        ListView {
            id: list
            objectName: "aliasList"
            anchors.fill: parent
            anchors.margins: Theme.spaceXs
            clip: true
            model: aliases.model
            boundsBehavior: Flickable.StopAtBounds
            delegate: AliasRow {}
        }
        Text {
            anchors.centerIn: parent
            visible: list.count === 0
            text: i18n.t("aliases_empty") + i18n.retranslate
            color: Theme.textFaint
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
        }
    }

    Text {
        id: summary
        objectName: "aliasSummary"
        anchors.bottom: parent.bottom
        text: aliases.summary
        color: Theme.textFaint
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }

    Connections {
        target: aliases
        function onRowAdded(rowId) {
            list.positionViewAtEnd()
            Qt.callLater(() => { const item = list.itemAtIndex(list.count - 1); if (item) item.focusAlias() })
        }
    }

    AliasTargetPanel {
        objectName: "aliasTargetPanel"
        width: parent.width
        height: parent.height
    }
}
