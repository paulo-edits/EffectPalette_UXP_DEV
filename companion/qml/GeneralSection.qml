import QtQuick
import "."

Column {
    objectName: "generalSection"
    width: parent ? parent.width : 0
    spacing: Theme.spaceLg

    Card {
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
                    // Activation broke the binding; restore it so tray changes show up here.
                    languageSelect.currentIndex = Qt.binding(() => general.languageIndex)
                }
            }
        }
        SettingRow {
            divider: true
            label: i18n.t("settings_animations") + i18n.retranslate
            hint: i18n.t("settings_animations_hint") + i18n.retranslate
            Switch { objectName: "animationsSwitch"; checked: general.animations
                     onToggled: (on) => general.set_animations(on) }
        }
        SettingRow {
            divider: true
            label: i18n.t("settings_easing") + i18n.retranslate
            hint: i18n.t("settings_easing_hint") + i18n.retranslate
            Switch { objectName: "easingSwitch"; checked: general.reconstructEasing
                     onToggled: (on) => general.set_reconstruct_easing(on) }
        }
        SettingRow {
            objectName: "startupRow"
            divider: true
            label: i18n.t("settings_startup") + i18n.retranslate
            error: general.startupError
            Switch { objectName: "startupSwitch"; checked: general.startWithWindows
                     onToggled: (on) => general.set_start_with_windows(on) }
        }
    }

    Card {
        SettingRow {
            label: i18n.t("settings_palette_shortcut") + i18n.retranslate
            hint: i18n.t("settings_palette_shortcut_hint") + i18n.retranslate
            Row { spacing: Theme.spaceXs; Keycap { key: "Ctrl" } Keycap { key: "Space" } }
        }
        SettingRow {
            divider: true
            label: i18n.t("settings_quit_shortcut") + i18n.retranslate
            Row { spacing: Theme.spaceXs; Keycap { key: "Ctrl" } Keycap { key: "Q" } }
        }
    }
}
