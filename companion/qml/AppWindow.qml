import QtQuick
import "."

// Reformulated FX.palette Settings window: compact top icon navigation (no bulky left
// sidebar, no redundant status pills), full-width clean hairline content.
Window {
    id: win
    objectName: "appWindow"
    width: 760; height: 640
    minimumWidth: 640; minimumHeight: 480
    visible: false
    color: Theme.surface
    title: "FX.palette"

    // Published for window_chrome.hit_test, in logical px.
    readonly property bool useCustomTitleBar: general.useCustomTitleBar !== false
    readonly property int chromeTitleHeight: 40
    readonly property int chromeButtonWidth: 46
    property bool maxButtonHovered: false

    readonly property var sections: ["general", "shortcuts", "aliases", "combos", "diagnostics"]
    property string section: "general"
    function showSection(name) {
        if (sections.indexOf(name) >= 0)
            section = name
    }

    onClosing: (close) => { close.accepted = false; win.hide() }

    Rectangle {
        id: titleBar
        objectName: "titleBar"
        visible: win.useCustomTitleBar
        width: parent.width; height: win.useCustomTitleBar ? win.chromeTitleHeight : 0
        color: Theme.surfaceRaised
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.borderSubtle }

        Row {
            x: Theme.spaceLg + 2
            anchors.verticalCenter: parent.verticalCenter
            spacing: 9
            AppLogo { anchors.verticalCenter: parent.verticalCenter }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "FX.palette"
                color: Theme.text
                font.family: Theme.displayFamily; font.pixelSize: 14
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: i18n.t("app_window_title") + i18n.retranslate
                color: Theme.textFaint
                font.family: Theme.fontFamily; font.pixelSize: 12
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

    // Compact horizontal top icon navigation bar (replaces the left sidebar).
    Rectangle {
        id: rail
        objectName: "rail"
        y: titleBar.height
        width: parent.width; height: 38
        color: Theme.surface
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.borderSubtle }

        Row {
            width: Math.min(parent.width - 48, 680)
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.verticalCenter: parent.verticalCenter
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
        x: 0; y: titleBar.height + rail.height
        width: parent.width; height: parent.height - titleBar.height - rail.height

        SectionPage {
            objectName: "page_general"
            anchors.fill: parent
            visible: win.section === "general"
            title: i18n.t("section_general") + i18n.retranslate
            description: ""
            GeneralSection {}
        }
        SectionPage {
            objectName: "page_shortcuts"
            anchors.fill: parent
            visible: win.section === "shortcuts"
            fillsHeight: true
            title: i18n.t("section_shortcuts") + i18n.retranslate
            description: ""
            ShortcutsSection {}
        }
        SectionPage {
            objectName: "page_aliases"
            anchors.fill: parent
            visible: win.section === "aliases"
            fillsHeight: true
            title: i18n.t("section_aliases") + i18n.retranslate
            description: ""
            AliasesSection {}
        }
        SectionPage {
            objectName: "page_combos"
            anchors.fill: parent
            visible: win.section === "combos"
            fillsHeight: true
            title: i18n.t("section_combos") + i18n.retranslate
            description: ""
            CombosSection {}
        }
        SectionPage {
            objectName: "page_diagnostics"
            anchors.fill: parent
            visible: win.section === "diagnostics"
            title: i18n.t("section_diagnostics") + i18n.retranslate
            description: ""
            DiagnosticsSection {}
        }

        Connections {
            target: diagnostics
            function onSectionRequested(name) { win.showSection(name) }
        }
    }
}
