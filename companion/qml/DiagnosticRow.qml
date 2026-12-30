import QtQuick
import "."

// Compact 36px 1-line health check row. Shows subtle ghost action on healthy rows,
// prominent amber warning + recommendation only when attention is needed.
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
    height: Math.max(36, texts.implicitHeight + 16)

    Rectangle {
        visible: row.index > 0
        x: Theme.spaceLg; width: parent.width - 2 * Theme.spaceLg; height: 1
        color: Theme.borderSubtle
    }

    Rectangle {
        objectName: "statusDot"
        x: Theme.spaceLg
        anchors.top: texts.top; anchors.topMargin: 5
        width: 7; height: 7; radius: 3.5
        color: row.healthy ? Theme.success : Theme.warning
    }

    Column {
        id: texts
        anchors.left: parent.left; anchors.leftMargin: Theme.spaceLg + 7 + Theme.spaceMd
        anchors.right: actionButton.left; anchors.rightMargin: Theme.spaceMd
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2

        Row {
            width: parent.width
            spacing: Theme.spaceSm
            Text {
                id: nameText
                text: row.name
                color: Theme.text
                font.family: Theme.fontFamily
                font.pixelSize: Theme.sizeBody
                font.weight: Font.Medium
            }
            Text {
                anchors.baseline: nameText.baseline
                width: Math.min(implicitWidth, parent.width - nameText.width - parent.spacing)
                text: row.details
                color: Theme.textFaint
                elide: Text.ElideMiddle
                font.family: Theme.fontFamily
                font.pixelSize: Theme.sizeCaption
            }
        }

        Text {
            visible: !row.healthy && row.recommendation.length > 0
            width: parent.width
            wrapMode: Text.WordWrap
            text: row.recommendation
            color: Theme.warning
            font.family: Theme.fontFamily
            font.pixelSize: Theme.sizeCaption
        }

        Text {
            objectName: "rowNote"
            visible: row.note.length > 0
            width: parent.width
            wrapMode: Text.WordWrap
            text: row.note
            color: Theme.accent
            font.family: Theme.fontFamily
            font.pixelSize: Theme.sizeCaption
        }
    }

    // Subtle ghost button on healthy rows; highlighted border when unhealthy.
    Rectangle {
        id: actionButton
        objectName: "actionButton"
        visible: row.action.length > 0
        anchors.right: parent.right; anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        width: visible ? (actionText.implicitWidth + 16) : 0
        height: 24
        radius: Theme.radiusSm
        color: actionArea.containsMouse
               ? Theme.surfaceOverlay
               : (row.healthy ? "transparent" : Qt.rgba(Theme.warning.r, Theme.warning.g, Theme.warning.b, 0.12))
        border.width: 1
        border.color: row.healthy
                      ? (actionArea.containsMouse ? Theme.border : "transparent")
                      : Qt.rgba(Theme.warning.r, Theme.warning.g, Theme.warning.b, 0.45)

        Text {
            id: actionText
            anchors.centerIn: parent
            text: row.actionLabel
            color: row.healthy
                   ? (actionArea.containsMouse ? Theme.text : Theme.textMuted)
                   : Theme.warning
            font.family: Theme.fontFamily
            font.pixelSize: Theme.sizeSmall
            font.weight: Font.Medium
        }

        MouseArea {
            id: actionArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: diagnostics.run_action(row.key)
        }
    }
}
