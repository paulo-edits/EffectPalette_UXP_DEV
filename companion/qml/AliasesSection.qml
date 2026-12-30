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
    }

    Rectangle {
        y: toolbar.height + Theme.spaceMd
        width: parent.width
        height: list.count > 0
                ? (parent.height - y - summary.height - Theme.spaceMd)
                : Math.min(200, parent.height - y - summary.height - Theme.spaceMd)
        radius: Theme.radiusLg
        color: Theme.surfaceRaised
        border.width: 1
        border.color: Theme.borderSubtle

        ListView {
            id: list
            objectName: "aliasList"
            anchors.fill: parent
            anchors.margins: Theme.spaceSm
            clip: true
            model: aliases.model
            boundsBehavior: Flickable.StopAtBounds
            delegate: AliasRow {}
        }

        Column {
            anchors.centerIn: parent
            visible: list.count === 0
            spacing: Theme.spaceSm
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: i18n.t("aliases_empty") + i18n.retranslate
                color: Theme.text
                font.family: Theme.displayFamily
                font.pixelSize: Theme.sizeTitle
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: i18n.t("aliases_hint") + i18n.retranslate
                color: Theme.textFaint
                font.family: Theme.fontFamily
                font.pixelSize: Theme.sizeCaption
            }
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
