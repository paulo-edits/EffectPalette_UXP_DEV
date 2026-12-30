import QtQuick
import "."

// Completely reformulated Diagnostics tab:
// 1) Compact Hero Status Bar (summary + version + quick Reload / Refresh actions)
// 2) Tight 1-line Health Check list (clean green dots, subtle ghost actions, expands only on issue)
// 3) Compact Premiere .kys Assistant + DEV log card
Column {
    objectName: "diagnosticsSection"
    width: parent ? parent.width : 0
    spacing: Theme.spaceLg

    // 1) Hero Health Status Card
    Rectangle {
        width: parent.width
        height: heroRow.implicitHeight + Theme.spaceLg * 2
        radius: Theme.radiusLg
        color: Theme.surfaceRaised
        border.width: 1
        border.color: Theme.borderSubtle

        Item {
            id: heroRow
            anchors.left: parent.left; anchors.leftMargin: Theme.spaceLg
            anchors.right: parent.right; anchors.rightMargin: Theme.spaceLg
            anchors.verticalCenter: parent.verticalCenter
            implicitHeight: Math.max(heroLeft.implicitHeight, heroButtons.implicitHeight)

            Column {
                id: heroLeft
                anchors.left: parent.left
                anchors.right: heroButtons.left; anchors.rightMargin: Theme.spaceMd
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2

                Row {
                    spacing: Theme.spaceSm
                    Text {
                        id: summaryText
                        objectName: "diagSummary"
                        text: diagnostics.summary
                        color: Theme.text
                        font.family: Theme.displayFamily
                        font.pixelSize: Theme.sizeTitle
                    }
                    Text {
                        objectName: "diagVersion"
                        anchors.baseline: summaryText.baseline
                        text: diagnostics.version
                        color: Theme.textFaint
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.sizeCaption
                    }
                }

                Text {
                    objectName: "diagStatus"
                    visible: diagnostics.status.length > 0
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: diagnostics.status
                    color: Theme.accent
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.sizeCaption
                }
            }

            Row {
                id: heroButtons
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.spaceSm

                Button {
                    id: reloadButton
                    objectName: "reloadCatalogsButton"
                    text: i18n.t("diag_reload_catalogs") + i18n.retranslate
                    onClicked: diagnostics.reload_catalogs()
                }
                Button {
                    id: refreshButton
                    objectName: "refreshDiagnosticsButton"
                    primary: true
                    text: i18n.t("diag_refresh") + i18n.retranslate
                    onClicked: diagnostics.refresh()
                }
            }
        }
    }

    // 2) Clean compact health checks
    Card {
        Repeater {
            model: diagnostics.model
            delegate: DiagnosticRow {}
        }
    }

    // 3) Premiere .kys assistant
    KysAssistantCard {}

    // 4) Dev-only error log
    Card {
        objectName: "logCard"
        visible: diagnostics.devBuild
        SettingRow {
            label: i18n.t("diag_log") + i18n.retranslate
            hint: diagnostics.logPath
            Button {
                objectName: "openLogButton"
                text: i18n.t("diag_open_log") + i18n.retranslate
                onClicked: diagnostics.open_log()
            }
        }
    }
}
