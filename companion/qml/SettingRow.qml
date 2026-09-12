import QtQuick
import "."

// Label (and an optional hint or inline error) on the left, the control on the right.
Item {
    id: row
    property string label
    property string hint: ""
    property string error: ""
    property bool divider: false
    default property alias trailing: slot.data

    width: parent ? parent.width : 0
    height: Math.max(50, texts.implicitHeight + 2 * Theme.spaceMd)

    Rectangle {
        visible: row.divider
        x: Theme.spaceLg; width: parent.width - 2 * Theme.spaceLg; height: 1
        color: Theme.border
    }
    Column {
        id: texts
        anchors.left: parent.left; anchors.leftMargin: Theme.spaceLg
        anchors.right: slot.left; anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        spacing: 3
        Text {
            width: parent.width
            text: row.label; color: Theme.text; elide: Text.ElideRight
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody; font.weight: Font.Medium
        }
        Text {
            visible: row.hint.length > 0 && row.error.length === 0
            width: parent.width
            text: row.hint; color: Theme.textFaint; wrapMode: Text.WordWrap
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
        Text {
            objectName: "rowError"
            visible: row.error.length > 0
            width: parent.width
            text: row.error; color: Theme.danger; wrapMode: Text.WordWrap
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
        }
    }
    Item {
        id: slot
        anchors.right: parent.right; anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        width: childrenRect.width; height: childrenRect.height
    }
}
