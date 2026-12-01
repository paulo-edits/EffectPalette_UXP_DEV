import QtQuick
import "."

// The FX.palette app window: our own title bar (window_chrome keeps it a real Windows
// window), a labelled rail, and one page per section.
Window {
    id: win
    objectName: "appWindow"
    width: 920; height: 620
    minimumWidth: 760; minimumHeight: 520
    visible: false
    color: Theme.surface
    title: "FX.palette"

    // Published for window_chrome.hit_test, in logical px.
    readonly property int chromeTitleHeight: 40
    readonly property int chromeButtonWidth: 46
    property bool maxButtonHovered: false

    readonly property var sections: ["general", "shortcuts", "aliases", "combos", "diagnostics"]
    property string section: "general"
    function showSection(name) {
        if (sections.indexOf(name) >= 0)
            section = name
    }

    // Closing keeps the window, and what you were doing in it, alive; it is only hidden.
    onClosing: (close) => { close.accepted = false; win.hide() }

    Rectangle {
        id: titleBar
        objectName: "titleBar"
        width: parent.width; height: win.chromeTitleHeight
        color: Theme.surfaceRaised
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }

        Row {
            x: Theme.spaceLg + 2
            anchors.verticalCenter: parent.verticalCenter
            spacing: 9
            AppLogo { anchors.verticalCenter: parent.verticalCenter }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "FX.palette"; color: Theme.text
                font.family: Theme.fontFamily; font.pixelSize: 13; font.bold: true
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: i18n.t("app_window_title") + i18n.retranslate
                color: Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: 13
            }
        }

        Row {
            anchors.right: parent.right
            height: parent.height
            TitleButton { objectName: "minimizeButton"; glyph: "min"; onClicked: win.showMinimized() }
            TitleButton {
                objectName: "maximizeButton"
                glyph: win.visibility === Window.Maximized ? "restore" : "max"
                externalHover: win.maxButtonHovered
                onClicked: win.visibility === Window.Maximized ? win.showNormal() : win.showMaximized()
            }
            TitleButton { objectName: "closeButton"; glyph: "close"; danger: true; onClicked: win.close() }
        }
    }

    Rectangle {
        id: rail
        objectName: "rail"
        y: titleBar.height
        width: 80; height: parent.height - titleBar.height
        color: Theme.surface
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.border }
        Column {
            x: Theme.spaceSm; y: Theme.spaceMd
            spacing: Theme.spaceXs
            Repeater {
                model: win.sections
                delegate: RailItem {
                    required property string modelData
                    objectName: "rail_" + modelData
                    kind: modelData
                    label: i18n.t("section_" + modelData) + i18n.retranslate
                    active: win.section === modelData
                    onClicked: win.showSection(modelData)
                }
            }
        }
    }

    Item {
        id: pages
        objectName: "sectionHost"
        x: rail.width; y: titleBar.height
        width: parent.width - rail.width; height: parent.height - titleBar.height

        SectionPage {
            objectName: "page_general"
            anchors.fill: parent
            visible: win.section === "general"
            title: i18n.t("section_general") + i18n.retranslate
            description: i18n.t("section_general_desc") + i18n.retranslate
            GeneralSection {}
        }
        SectionPage {
            objectName: "page_shortcuts"
            anchors.fill: parent
            visible: win.section === "shortcuts"
            fillsHeight: true
            title: i18n.t("section_shortcuts") + i18n.retranslate
            description: i18n.t("section_shortcuts_desc") + i18n.retranslate
            ShortcutsSection {}
        }
        SectionPage {
            objectName: "page_aliases"
            anchors.fill: parent
            visible: win.section === "aliases"
            fillsHeight: true
            title: i18n.t("section_aliases") + i18n.retranslate
            description: i18n.t("section_aliases_desc") + i18n.retranslate
            AliasesSection {}
        }
        SectionPage {
            objectName: "page_combos"
            anchors.fill: parent
            visible: win.section === "combos"
            fillsHeight: true
            title: i18n.t("section_combos") + i18n.retranslate
            description: i18n.t("section_combos_desc") + i18n.retranslate
            CombosSection {}
        }
        SectionPage {
            objectName: "page_diagnostics"
            anchors.fill: parent
            visible: win.section === "diagnostics"
            title: i18n.t("section_diagnostics") + i18n.retranslate
            description: i18n.t("section_diagnostics_desc") + i18n.retranslate
            DiagnosticsSection {}
        }

        // A diagnostic's "Edit shortcuts" action moves the window to that section.
        Connections {
            target: diagnostics
            function onSectionRequested(name) { win.showSection(name) }
        }
    }
}
