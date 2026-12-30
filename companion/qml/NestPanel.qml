import QtQuick
import "."

Item {
    id: control

    property bool open: false
    property alias nestName: nameInput.text
    property string titleKey: "nest_dialog_question"
    property string labelKey: "nest_name_label"
    property string hintKey: "nest_name_hint"
    property string confirmKey: "nest_confirm"
    property color accentColor: Theme.accent

    signal confirmed(string name)
    signal cancelled()

    function configure(tKey, lKey, hKey, cKey) {
        titleKey = tKey || "nest_dialog_question"
        labelKey = lKey || "nest_name_label"
        hintKey = hKey || "nest_name_hint"
        confirmKey = cKey || "nest_confirm"
        nameInput.text = ""
    }
    function takeFocus() { nameInput.forceActiveFocus() }
    function confirm() { control.confirmed(nameInput.text.trim()); control.open = false }
    function cancel() { control.open = false; control.cancelled() }

    implicitHeight: open ? (panelBody.implicitHeight + Theme.spaceLg * 2 + Theme.spaceSm * 2) : 0
    clip: true

    Behavior on implicitHeight {
        enabled: Theme.animationsEnabled
        NumberAnimation { duration: Theme.durBase; easing.type: Theme.easeDecel }
    }

    Rectangle {
        anchors.fill: parent
        anchors.margins: Theme.spaceSm
        radius: Theme.radiusMd
        color: Theme.surfaceRaised
        border.width: 1
        border.color: Theme.border
        opacity: control.open ? 1 : 0

        Behavior on opacity {
            enabled: Theme.animationsEnabled
            NumberAnimation { duration: Theme.durFast }
        }

        Column {
            id: panelBody
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.spaceLg
            spacing: Theme.spaceMd

            Text {
                text: i18n.t(control.titleKey) + i18n.retranslate
                color: Theme.text
                font.family: Theme.displayFamily
                font.pixelSize: Theme.sizeTitle
            }

            Text {
                text: i18n.t(control.labelKey) + i18n.retranslate
                color: Theme.textMuted
                font.family: Theme.fontFamily
                font.pixelSize: Theme.sizeCaption
                font.weight: Font.Medium
            }

            Rectangle {
                width: parent.width
                height: 28
                radius: Theme.radiusSm
                color: Theme.surface
                border.width: 1
                border.color: nameInput.activeFocus ? control.accentColor : Theme.border

                TextInput {
                    id: nameInput
                    anchors.fill: parent
                    anchors.leftMargin: Theme.spaceSm
                    anchors.rightMargin: Theme.spaceSm
                    verticalAlignment: TextInput.AlignVCenter
                    color: Theme.text
                    selectionColor: control.accentColor
                    selectedTextColor: "#0B0C0F"
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.sizeBody
                    onAccepted: control.confirm()
                    Keys.onEscapePressed: control.cancel()

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: i18n.t(control.hintKey) + i18n.retranslate
                        color: Theme.textFaint
                        font: nameInput.font
                        visible: nameInput.text.length === 0
                    }
                }
            }

            Row {
                anchors.right: parent.right
                spacing: Theme.spaceSm

                Rectangle {
                    width: cancelLabel.implicitWidth + Theme.spaceLg * 2
                    height: 26
                    radius: Theme.radiusSm
                    color: cancelArea.containsMouse ? Theme.surfaceOverlay : "transparent"
                    border.width: 1
                    border.color: Theme.border

                    Text {
                        id: cancelLabel
                        anchors.centerIn: parent
                        text: i18n.t("nest_cancel") + i18n.retranslate
                        color: Theme.textMuted
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.sizeSmall
                    }

                    MouseArea {
                        id: cancelArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: control.cancel()
                    }
                }

                Rectangle {
                    width: confirmLabel.implicitWidth + Theme.spaceLg * 2
                    height: 26
                    radius: Theme.radiusSm
                    color: confirmArea.containsMouse ? Qt.lighter(control.accentColor, 1.1) : control.accentColor

                    Text {
                        id: confirmLabel
                        anchors.centerIn: parent
                        text: i18n.t(control.confirmKey) + i18n.retranslate
                        color: "#0B0C0F"
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.sizeSmall
                        font.weight: Font.DemiBold
                    }

                    MouseArea {
                        id: confirmArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: control.confirm()
                    }
                }
            }
        }
    }
}
