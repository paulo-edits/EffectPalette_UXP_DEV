import QtQuick
import "."

Column {
    objectName: "diagnosticsSection"
    width: parent ? parent.width : 0
    spacing: Theme.spaceLg

    Item {
        width: parent.width
        height: Math.max(refreshButton.height, summaryText.implicitHeight)
        Text {
            id: summaryText
            objectName: "diagSummary"
            anchors.left: parent.left
            anchors.right: reloadButton.left; anchors.rightMargin: Theme.spaceMd
            anchors.verticalCenter: parent.verticalCenter
            text: diagnostics.summary; color: Theme.text; elide: Text.ElideRight
            font.family: Theme.fontFamily; font.pixelSize: Theme.sizeBody; font.weight: Font.Medium
        }
        Button {
            id: reloadButton
            objectName: "reloadCatalogsButton"
            anchors.right: refreshButton.left; anchors.rightMargin: Theme.spaceSm
            anchors.verticalCenter: parent.verticalCenter
            text: i18n.t("diag_reload_catalogs") + i18n.retranslate
            onClicked: diagnostics.reload_catalogs()
        }
        Button {
            id: refreshButton
            objectName: "refreshDiagnosticsButton"
            primary: true
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            text: i18n.t("diag_refresh") + i18n.retranslate
            onClicked: diagnostics.refresh()
        }
    }

    Text {
        objectName: "diagStatus"
        visible: diagnostics.status.length > 0
        width: parent.width
        wrapMode: Text.WordWrap
        text: diagnostics.status; color: Theme.textMuted
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }

    Card {
        Repeater {
            model: diagnostics.model
            delegate: DiagnosticRow {}
        }
    }

    KysAssistantCard {}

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

    Text {
        objectName: "diagVersion"
        text: diagnostics.version; color: Theme.textFaint
        font.family: Theme.fontFamily; font.pixelSize: Theme.sizeCaption
    }
}
