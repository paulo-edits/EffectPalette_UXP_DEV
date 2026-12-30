import QtQuick
import "."

Column {
    objectName: "generalSection"
    width: parent ? parent.width : 0
    spacing: Theme.spaceLg

    Card {
        title: i18n.t("settings_group_interface") + i18n.retranslate
        SettingRow {
            label: i18n.t("settings_language") + i18n.retranslate
            Select {
                id: languageSelect
                objectName: "languageSelect"
                model: general.languages
                textRole: "label"
                currentIndex: general.languageIndex
                onActivated: (index) => {
                    general.set_language(general.languages[index].code)
                    languageSelect.currentIndex = Qt.binding(() => general.languageIndex)
                }
            }
        }
        SettingRow {
            divider: true
            label: i18n.t("settings_ui_density") + i18n.retranslate
            Select {
                id: uiDensitySelect
                objectName: "uiDensitySelect"
                model: general.uiDensities
                textRole: "label"
                currentIndex: general.uiDensityIndex
                onActivated: (index) => {
                    general.set_ui_density(general.uiDensities[index].code)
                    uiDensitySelect.currentIndex = Qt.binding(() => general.uiDensityIndex)
                }
            }
        }
        SettingRow {
            divider: true
            label: i18n.t("settings_animations") + i18n.retranslate
            Switch { objectName: "animationsSwitch"; checked: general.animations
                     onToggled: (on) => general.set_animations(on) }
        }
        SettingRow {
            objectName: "startupRow"
            divider: true
            label: i18n.t("settings_startup") + i18n.retranslate
            error: general.startupError
            Switch { objectName: "startupSwitch"; checked: general.startWithWindows
                     onToggled: (on) => general.set_start_with_windows(on) }
        }
        SettingRow {
            objectName: "paletteShortcutRow"
            divider: true
            label: i18n.t("settings_palette_shortcut") + i18n.retranslate
            error: general.paletteShortcutError
            Rectangle {
                id: paletteShortcutCell
                objectName: "paletteShortcutCell"
                width: general.capturingKey === "palette"
                       ? Math.max(120, paletteCaptureText.implicitWidth + Theme.spaceMd)
                       : (paletteKeyRow.implicitWidth + 12)
                height: 28
                radius: Theme.radiusSm
                color: general.capturingKey === "palette" ? Theme.surfaceOverlay : "transparent"
                border.color: general.capturingKey === "palette"
                              ? Theme.accent
                              : (paletteShortcutArea.containsMouse ? Theme.border : "transparent")
                Row {
                    id: paletteKeyRow
                    anchors.centerIn: parent
                    spacing: Theme.spaceXs
                    visible: general.capturingKey !== "palette"
                    Repeater {
                        model: general.paletteShortcut.length > 0 ? general.paletteShortcut.split("+") : []
                        delegate: Keycap { required property string modelData; key: modelData }
                    }
                }
                Text {
                    id: paletteCaptureText
                    objectName: "paletteCapturePrompt"
                    visible: general.capturingKey === "palette"
                    anchors.centerIn: parent
                    text: i18n.t("shortcuts_press_keys") + i18n.retranslate
                    color: Theme.accent
                    font.family: Theme.fontFamily; font.pixelSize: Theme.sizeSmall
                }
                MouseArea {
                    id: paletteShortcutArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: general.begin_capture("palette")
                }
            }
        }
    }

    Card {
        title: i18n.t("settings_group_favorites") + i18n.retranslate
        SettingRow {
            objectName: "favoritesTemplateRow"
            label: i18n.t("settings_favorites_template") + i18n.retranslate
            hint: general.favoritesSummary
            error: general.favoritesError
            Row {
                spacing: Theme.spaceSm
                Button {
                    objectName: "openTemplateButton"
                    text: i18n.t("settings_favorites_open_template") + i18n.retranslate
                    onClicked: general.open_template_project()
                }
                Button {
                    objectName: "openTemplateFolderButton"
                    text: i18n.t("diag_action_open_shortcut_folder") + i18n.retranslate
                    onClicked: general.open_template_folder()
                }
            }
        }
        SettingRow {
            objectName: "favoritesMediaRow"
            divider: true
            label: i18n.t("settings_favorites_media") + i18n.retranslate
            Button {
                objectName: "addFavoriteMediaButton"
                text: i18n.t("settings_favorites_add_media") + i18n.retranslate
                onClicked: general.add_custom_favorite()
            }
        }
        Repeater {
            model: general.customFavorites
            delegate: SettingRow {
                required property var modelData
                divider: true
                label: modelData.name
                hint: modelData.mediaPath
                IconButton {
                    tip: i18n.t("shortcuts_remove") + i18n.retranslate
                    onClicked: general.remove_custom_favorite(modelData.mediaPath)
                }
            }
        }
    }

    Card {
        title: i18n.t("settings_group_premiere") + i18n.retranslate
        SettingRow {
            visible: general.nativePresetApplyAvailable
            label: i18n.t("settings_native_preset_apply") + i18n.retranslate
            Switch { objectName: "nativePresetApplySwitch"; checked: general.nativePresetApply
                     onToggled: (on) => general.set_native_preset_apply(on) }
        }
        SettingRow {
            divider: general.nativePresetApplyAvailable
            label: i18n.t("settings_easing") + i18n.retranslate
            Switch { objectName: "easingSwitch"; checked: general.reconstructEasing
                     onToggled: (on) => general.set_reconstruct_easing(on) }
        }
        SettingRow {
            objectName: "nestBinRow"
            divider: true
            label: i18n.t("settings_nest_bin") + i18n.retranslate
            TextField {
                id: nestBinField
                objectName: "nestBinField"
                implicitWidth: 186
                text: general.nestBin
                placeholder: "Nested Clips"
                onAccepted: general.set_nest_bin(text)
                onTextChanged: if (text.length > 0 && text !== general.nestBin) nestBinDebounce.restart()
                Timer {
                    id: nestBinDebounce
                    interval: 450
                    onTriggered: general.set_nest_bin(nestBinField.text)
                }
            }
        }
        SettingRow {
            objectName: "nestPrefixRow"
            divider: true
            label: i18n.t("settings_nest_prefix") + i18n.retranslate
            TextField {
                id: nestPrefixField
                objectName: "nestPrefixField"
                implicitWidth: 186
                text: general.nestPrefix
                placeholder: "FXN-"
                onAccepted: general.set_nest_prefix(text)
                onTextChanged: if (text.length > 0 && text !== general.nestPrefix) nestPrefixDebounce.restart()
                Timer {
                    id: nestPrefixDebounce
                    interval: 450
                    onTriggered: general.set_nest_prefix(nestPrefixField.text)
                }
            }
        }
    }

    Card {
        title: i18n.t("settings_group_backup") + i18n.retranslate
        SettingRow {
            objectName: "settingsBackupRow"
            label: i18n.t("settings_backup") + i18n.retranslate
            hint: general.backupStatus
            error: general.backupError
            Row {
                spacing: Theme.spaceSm
                Button {
                    objectName: "exportSettingsButton"
                    text: i18n.t("settings_export") + i18n.retranslate
                    onClicked: general.export_settings()
                }
                Button {
                    objectName: "importSettingsButton"
                    text: i18n.t("settings_import") + i18n.retranslate
                    onClicked: general.import_settings()
                }
            }
        }
    }
}
