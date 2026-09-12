import QtQuick
import "."

// `checked` mirrors the view-model; a click only *asks* (toggled), so a refused change
// (Windows declining start-up, say) leaves the switch where it was.
Item {
    id: control
    property bool checked: false
    signal toggled(bool checked)

    width: 36; height: 20
    activeFocusOnTab: true
    Accessible.role: Accessible.CheckBox
    Accessible.checked: checked

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: control.checked ? Theme.accent : Theme.surfaceOverlay
        border.color: control.checked || control.activeFocus ? Theme.accent : Theme.border
        Behavior on color {
            enabled: Theme.animationsEnabled
            ColorAnimation { duration: Theme.durFast }
        }
    }
    Rectangle {
        width: 14; height: 14; radius: 7; y: 3
        x: control.checked ? control.width - width - 3 : 3
        color: "white"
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
