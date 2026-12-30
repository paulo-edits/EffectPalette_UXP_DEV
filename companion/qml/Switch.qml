import QtQuick
import "."

// Compact tight-cornered studio toggle switch.
Item {
    id: control
    property bool checked: false
    signal toggled(bool checked)

    width: 34; height: 18
    activeFocusOnTab: true
    Accessible.role: Accessible.CheckBox
    Accessible.checked: checked

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusSm
        color: control.checked ? Theme.accent : Theme.surfaceOverlay
        border.width: 1
        border.color: control.checked || control.activeFocus ? Theme.accent : Theme.border
        Behavior on color {
            enabled: Theme.animationsEnabled
            ColorAnimation { duration: Theme.durFast }
        }
    }
    Rectangle {
        width: 12; height: 12; radius: 2; y: 3
        x: control.checked ? control.width - width - 3 : 3
        color: control.checked ? "#0B0C0F" : Theme.textMuted
        Behavior on x {
            enabled: Theme.animationsEnabled
            NumberAnimation { duration: Theme.durFast; easing.type: Theme.easeStandard }
        }
    }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: control.toggled(!control.checked)
    }
    Keys.onSpacePressed: control.toggled(!control.checked)
}
