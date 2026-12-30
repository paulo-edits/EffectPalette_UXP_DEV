import QtQuick
import QtQuick.Controls
import "."

// Manage Action Stacks (Combos): properly padded combo cards, aligned headers & steps.
Item {
    id: root
    objectName: "combosSection"
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0

    Column {
        anchors.fill: parent
        spacing: Theme.spaceMd

        Row {
            width: parent.width
            spacing: Theme.spaceSm
            Button {
                objectName: "addComboButton"
                primary: true
                text: i18n.t("combos_add") + i18n.retranslate
                onClicked: combos.add_combo()
            }
        }

        Flickable {
            width: parent.width
            height: parent.height - 40
            contentWidth: width
            contentHeight: combosColumn.implicitHeight + Theme.spaceLg
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            Column {
                id: combosColumn
                width: parent.width
                spacing: Theme.spaceMd

                Rectangle {
                    visible: combos.count === 0
                    width: parent.width
                    height: 160
                    radius: Theme.radiusLg
                    color: Theme.surfaceRaised
                    border.width: 1
                    border.color: Theme.borderSubtle

                    Column {
                        anchors.centerIn: parent
                        spacing: Theme.spaceSm
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: i18n.t("combos_empty") + i18n.retranslate
                            color: Theme.textMuted
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.sizeBody
                        }
                    }
                }

                Repeater {
                    model: combos.combos
                    delegate: Rectangle {
                        id: comboCard
                        required property var modelData
                        width: combosColumn.width
                        height: cardInner.implicitHeight + Theme.spaceLg * 2
                        radius: Theme.radiusLg
                        color: Theme.surfaceRaised
                        border.width: 1
                        border.color: Theme.borderSubtle

                        Column {
                            id: cardInner
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.margins: Theme.spaceLg
                            spacing: Theme.spaceSm

                            Row {
                                width: parent.width
                                spacing: Theme.spaceSm

                                TextField {
                                    id: nameInput
                                    width: Math.max(140, parent.width - addStepBtn.width - removeComboBtn.width - 2 * parent.spacing)
                                    text: comboCard.modelData.name
                                    onAccepted: combos.rename_combo(comboCard.modelData.id, text)
                                    onTextChanged: if (text.length > 0 && text !== comboCard.modelData.name) renameTimer.restart()
                                    Timer {
                                        id: renameTimer
                                        interval: 450
                                        onTriggered: combos.rename_combo(comboCard.modelData.id, nameInput.text)
                                    }
                                }

                                Button {
                                    id: addStepBtn
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: i18n.t("combos_add_step") + i18n.retranslate
                                    onClicked: combos.open_picker(comboCard.modelData.id)
                                }

                                IconButton {
                                    id: removeComboBtn
                                    anchors.verticalCenter: parent.verticalCenter
                                    tip: i18n.t("shortcuts_remove") + i18n.retranslate
                                    onClicked: combos.remove_combo(comboCard.modelData.id)
                                }
                            }

                            Repeater {
                                model: comboCard.modelData.steps
                                delegate: Rectangle {
                                    id: stepRow
                                    required property var modelData
                                    required property int index
                                    width: cardInner.width
                                    height: 34
                                    radius: Theme.radiusMd
                                    color: Theme.surface
                                    border.width: 1
                                    border.color: Theme.borderSubtle

                                    Row {
                                        anchors.fill: parent
                                        anchors.leftMargin: Theme.spaceMd
                                        anchors.rightMargin: Theme.spaceSm
                                        spacing: Theme.spaceSm

                                        Text {
                                            id: stepNum
                                            anchors.verticalCenter: parent.verticalCenter
                                            width: 18
                                            text: (stepRow.index + 1) + "."
                                            color: Theme.textFaint
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Theme.sizeCaption
                                        }

                                        Text {
                                            anchors.verticalCenter: parent.verticalCenter
                                            width: Math.max(80, parent.width - stepNum.width - stepActions.width - 2 * parent.spacing)
                                            text: stepRow.modelData.name
                                            color: Theme.text
                                            elide: Text.ElideRight
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Theme.sizeBody
                                        }

                                        Row {
                                            id: stepActions
                                            anchors.verticalCenter: parent.verticalCenter
                                            spacing: Theme.spaceXs

                                            Button {
                                                anchors.verticalCenter: parent.verticalCenter
                                                implicitWidth: 26
                                                implicitHeight: 24
                                                text: "↑"
                                                visible: stepRow.index > 0
                                                onClicked: combos.move_step(comboCard.modelData.id, stepRow.index, -1)
                                            }

                                            Button {
                                                anchors.verticalCenter: parent.verticalCenter
                                                implicitWidth: 26
                                                implicitHeight: 24
                                                text: "↓"
                                                visible: stepRow.index < comboCard.modelData.stepCount - 1
                                                onClicked: combos.move_step(comboCard.modelData.id, stepRow.index, 1)
                                            }

                                            IconButton {
                                                anchors.verticalCenter: parent.verticalCenter
                                                tip: i18n.t("shortcuts_remove") + i18n.retranslate
                                                onClicked: combos.remove_step(comboCard.modelData.id, stepRow.index)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // Searchable step picker overlay
    Rectangle {
        id: pickerBackdrop
        objectName: "comboPickerOverlay"
        anchors.fill: parent
        visible: combos.pickerOpen
        color: Qt.rgba(0, 0, 0, 0.52)

        MouseArea {
            anchors.fill: parent
            onClicked: combos.close_picker()
        }

        Rectangle {
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            width: Math.min(340, parent.width - 32)
            color: Theme.surfaceRaised
            border.width: 1
            border.color: Theme.border
            radius: Theme.radiusLg

            MouseArea { anchors.fill: parent }

            Column {
                anchors.fill: parent
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceSm

                Item {
                    width: parent.width; height: 28
                    Text {
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        text: i18n.t("combos_picker_title") + i18n.retranslate
                        color: Theme.text
                        font.family: Theme.displayFamily
                        font.pixelSize: Theme.sizeTitle
                    }
                    IconButton {
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        onClicked: combos.close_picker()
                    }
                }

                TextField {
                    id: pickerSearch
                    width: parent.width
                    placeholder: i18n.t("search_placeholder") + i18n.retranslate
                    onTextChanged: combos.set_picker_query(text)
                }

                ListView {
                    width: parent.width
                    height: parent.height - 82
                    clip: true
                    model: combos.pickerModel
                    delegate: Rectangle {
                        required property string name
                        required property string category
                        required property int stepIndex
                        width: ListView.view.width
                        height: 38
                        radius: Theme.radiusMd
                        color: pickArea.containsMouse ? Theme.surfaceOverlay : "transparent"

                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left; anchors.leftMargin: Theme.spaceSm
                            anchors.right: parent.right; anchors.rightMargin: Theme.spaceSm
                            Text {
                                width: parent.width
                                text: name
                                color: Theme.text
                                elide: Text.ElideRight
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.sizeBody
                            }
                            Text {
                                width: parent.width
                                text: category
                                color: Theme.textFaint
                                elide: Text.ElideRight
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.sizeCaption
                            }
                        }

                        MouseArea {
                            id: pickArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: combos.pick_step(stepIndex)
                        }
                    }
                }
            }
        }
    }
}
