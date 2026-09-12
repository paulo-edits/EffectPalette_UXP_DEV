import QtQuick
import "."

// One health check: a status dot, its name and details, the recommendation, the recommended
// action as a button, and what that action last reported.
Item {
    id: row
    objectName: "diagnosticRow"
    required property int index
    required property string key
    required property string name
    required property bool healthy
    required property string details
    required property string recommendation
    required property string action
    required property string actionLabel
    required property string note

    width: parent ? parent.width : 0
    height: Math.max(58, texts.implicitHeight + 2 * Theme.spaceMd)

    Rectangle {
        visible: row.index > 0
        x: Theme.spaceLg; width: parent.width - 2 * Theme.spaceLg; height: 1
        color: Theme.border
    }
    Rectangle {
        objectName: "statusDot"
        x: Theme.spaceLg
        anchors.top: texts.top; anchors.topMargin: 5
        width: 8; height: 8; radius: 4
        color: row.healthy ? Theme.success : Theme.warning
    }
    Column {
        id: texts
        anchors.left: parent.left; anchors.leftMargin: Theme.spaceLg + 8 + Theme.spaceMd
        anchors.right: actionButton.left; anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        Row {
            width: parent.width
            spacing: Theme.spaceSm
            Text {
                id: nameText
                text: row.name; color: Theme.text
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody; font.weight: Font.Medium
            }
            Text {
                anchors.baseline: nameText.baseline
                width: Math.min(implicitWidth, parent.width - nameText.width - parent.spacing)
                text: row.details; color: Theme.textFaint; elide: Text.ElideMiddle
                font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
            }
        }
        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            text: row.recommendation
            color: row.healthy ? Theme.textMuted : Theme.warning
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
        Text {
            objectName: "rowNote"
            visible: row.note.length > 0
            width: parent.width
            wrapMode: Text.WordWrap
            text: row.note; color: Theme.accent
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
    }
    Button {
        id: actionButton
        objectName: "actionButton"
        visible: row.action.length > 0
        anchors.right: parent.right; anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        text: row.actionLabel
        onClicked: diagnostics.run_action(row.key)
    }
}
