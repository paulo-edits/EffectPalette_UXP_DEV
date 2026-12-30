import QtQuick
import QtQuick.Controls
import "."

// Status strip: completely hidden unless an apply action has something to report.
Item {
    id: control

    property string status: ""
    property bool busy: false
    property string applyPhase: "idle"

    readonly property bool shown: status.length > 0

    implicitHeight: shown ? 28 : 0
    clip: true

    Behavior on implicitHeight {
        enabled: Theme.animationsEnabled
        NumberAnimation { duration: Theme.durBase; easing.type: Theme.easeDecel }
    }

    Rectangle {
        anchors.top: parent.top
        width: parent.width
        height: 1
        color: Theme.borderSubtle
    }

    Text {
        id: statusLabel
        anchors.left: parent.left
        anchors.leftMargin: Theme.spaceLg
        anchors.right: progress.left
        anchors.rightMargin: Theme.spaceMd
        anchors.verticalCenter: parent.verticalCenter
        text: control.status
        elide: Text.ElideRight
        font.family: Theme.fontFamily
        font.pixelSize: Theme.sizeCaption
        color: control.applyPhase === "success" ? Theme.success
             : control.applyPhase === "error"   ? Theme.warning
             : Theme.textMuted

        Behavior on color {
            enabled: Theme.animationsEnabled
            ColorAnimation { duration: Theme.durBase }
        }
    }

    ProgressBar {
        id: progress
        width: 64
        anchors.right: parent.right
        anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        indeterminate: true
        visible: control.busy
        opacity: control.busy ? 1 : 0

        Behavior on opacity {
            enabled: Theme.animationsEnabled
            NumberAnimation { duration: Theme.durFast }
        }
    }
}
