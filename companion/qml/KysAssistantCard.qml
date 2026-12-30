import QtQuick
import "."

// Expandable Premiere .kys profile assistant inside Diagnostics:
// lists all 19 internal commands (Nest, 16 Labels, Label Group, Add Tracks),
// their current binding status, and one-click Configure / Restore Backup actions.
Card {
    id: card
    objectName: "kysAssistantCard"
    property bool expanded: false

    SettingRow {
        label: i18n.t("kys_assistant_title") + i18n.retranslate
        hint: diagnostics.kysProfilePath.length > 0
              ? (i18n.t("kys_assistant_summary")
                 .replace("{bound}", diagnostics.kysBoundCount)
                 .replace("{total}", diagnostics.kysTotalCount))
              : (i18n.t("kys_assistant_no_profile") + i18n.retranslate)
        Row {
            spacing: Theme.spaceSm
            Button {
                objectName: "kysExpandButton"
                text: (card.expanded ? i18n.t("kys_assistant_collapse") : i18n.t("kys_assistant_expand")) + i18n.retranslate
                onClicked: card.expanded = !card.expanded
            }
            Button {
                objectName: "kysConfigureButton"
                primary: diagnostics.kysBoundCount < diagnostics.kysTotalCount
                text: i18n.t("kys_assistant_configure") + i18n.retranslate
                onClicked: diagnostics.configure_kys()
            }
            Button {
                objectName: "kysRestoreButton"
                visible: diagnostics.kysBackups.length > 0
                text: i18n.t("kys_assistant_restore") + i18n.retranslate
                onClicked: diagnostics.restore_kys_backup(diagnostics.kysBackups[0].path)
            }
        }
    }

    Text {
        objectName: "kysAssistantNote"
        visible: diagnostics.kysNote.length > 0
        width: parent.width
        leftPadding: Theme.spaceLg
        rightPadding: Theme.spaceLg
        bottomPadding: Theme.spaceSm
        wrapMode: Text.WordWrap
        text: diagnostics.kysNote
        color: Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.sizeCaption
    }

    Column {
        visible: card.expanded
        width: parent.width
        leftPadding: Theme.spaceLg
        rightPadding: Theme.spaceLg
        bottomPadding: Theme.spaceMd
        spacing: 4

        Repeater {
            model: diagnostics.kysCommands
            delegate: Rectangle {
                required property var modelData
                width: parent.width - 2 * Theme.spaceLg
                height: 28
                radius: Theme.radiusSm
                color: Theme.surface

                Row {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.spaceSm
                    anchors.rightMargin: Theme.spaceSm
                    spacing: Theme.spaceSm

                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 7; height: 7; radius: 3.5
                        color: modelData.bound ? Theme.success : Theme.warning
                    }

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.max(120, parent.width - 170)
                        text: modelData.label + " (" + modelData.command + ")"
                        color: Theme.text
                        elide: Text.ElideRight
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.sizeCaption
                    }

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 140
                        horizontalAlignment: Text.AlignRight
                        text: modelData.bound
                              ? modelData.shortcutText
                              : (i18n.t("kys_assistant_missing") + i18n.retranslate)
                        color: modelData.bound ? Theme.textMuted : Theme.warning
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.sizeCaption
                    }
                }
            }
        }
    }
}
