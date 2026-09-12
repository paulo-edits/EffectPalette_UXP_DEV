import QtQuick
import "."

// One alias: the short name (edited in place), the query it stands for (picked from the
// catalog), a remove button, and a red note underneath when the row has a problem.
Item {
    id: row
    objectName: "aliasRow"
    required property int index
    required property int rowId
    required property string alias
    required property string target
    required property string rowState
    required property string message
    function focusAlias() { aliasField.takeFocus() }

    width: ListView.view ? ListView.view.width : 0
    height: message.length > 0 ? 64 : 46

    Row {
        id: fields
        x: Theme.spaceMd; y: 7
        width: parent.width - 2 * Theme.spaceMd
        spacing: Theme.spaceMd
        TextField {
            id: aliasField
            objectName: "aliasField"
            width: 170
            text: row.alias
            placeholder: i18n.t("aliases_alias_placeholder") + i18n.retranslate
            onTextChanged: aliases.set_alias(row.rowId, text)
        }
        Rectangle {
            objectName: "targetCell"
            width: parent.width - aliasField.width - removeButton.width - 2 * parent.spacing
            height: 32
            radius: Theme.radiusSm + 1
            color: targetArea.containsMouse ? Theme.surfaceOverlay : "transparent"
            border.color: row.rowState === "error" ? Theme.danger : Theme.border
            Text {
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceMd; anchors.rightMargin: Theme.spaceMd
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
                text: row.target.length > 0 ? row.target : (i18n.t("aliases_choose_target") + i18n.retranslate)
                color: row.target.length > 0 ? Theme.text : Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody
            }
            MouseArea {
                id: targetArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: aliases.open_picker(row.rowId)
            }
        }
        IconButton {
            id: removeButton
            objectName: "removeButton"
            y: 4
            tip: i18n.t("aliases_remove") + i18n.retranslate
            onClicked: aliases.remove(row.rowId)
        }
    }
    Text {
        objectName: "rowMessage"
        visible: row.message.length > 0
        x: fields.x + 2; y: fields.y + 36
        width: fields.width
        text: row.message
        elide: Text.ElideRight
        color: row.rowState === "error" ? Theme.danger : Theme.warning
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }
}
