import QtQuick
import "."

// Pure minimal search bar: crisp magnifier icon, optional inline active-filter chip
// (only visible when filtering by a category), and Cal Sans search input.
Item {
    id: control

    property alias text: input.text
    property bool inputHasFocus: input.activeFocus
    property color accentColor: Theme.accent
    property string activeCategory: "Todos"

    signal accepted()
    signal acceptedWithModifiers(int modifiers)
    signal moveSelection(int delta)
    signal dismissed()
    signal refreshRequested()
    signal cycleCategory(int step)
    signal clearCategoryRequested()
    signal pinToggleRequested()
    signal quickApplyIndexRequested(int index)

    function takeFocus() { input.forceActiveFocus() }

    readonly property bool hasFilter: activeCategory.length > 0 && activeCategory !== "Todos"
    readonly property color filterColor: metrics.accentFor(activeCategory)

    implicitHeight: metrics.searchHeight

    Canvas {
        id: searchIcon
        objectName: "searchIcon"
        width: 15; height: 15
        anchors.left: parent.left
        anchors.leftMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        property color tint: control.hasFilter ? control.filterColor : Theme.textMuted
        onTintChanged: requestPaint()
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            ctx.strokeStyle = "" + tint
            ctx.lineWidth = 1.7
            ctx.lineCap = "round"
            ctx.beginPath(); ctx.arc(6.5, 6.5, 4.6, 0, Math.PI * 2); ctx.stroke()
            ctx.beginPath(); ctx.moveTo(10.0, 10.0); ctx.lineTo(13.5, 13.5); ctx.stroke()
        }
    }

    // Only shown when a category filter is active (e.g. via Tab or /trans).
    Rectangle {
        id: activeFilterChip
        objectName: "activeFilterChip"
        visible: control.hasFilter
        anchors.left: searchIcon.right
        anchors.leftMargin: visible ? Theme.spaceMd : 0
        anchors.verticalCenter: parent.verticalCenter
        width: visible ? chipRow.implicitWidth + 12 : 0
        height: 22
        radius: Theme.radiusSm
        color: Qt.rgba(control.filterColor.r, control.filterColor.g, control.filterColor.b, 0.16)
        border.width: 1
        border.color: Qt.rgba(control.filterColor.r, control.filterColor.g, control.filterColor.b, 0.42)

        Row {
            id: chipRow
            anchors.centerIn: parent
            spacing: 4
            Text {
                text: i18n.category(control.activeCategory) + i18n.retranslate
                color: control.filterColor
                font.family: Theme.fontFamily
                font.pixelSize: Theme.sizeSmall
                font.weight: Font.Medium
            }
            Text {
                text: "×"
                color: control.filterColor
                opacity: 0.75
                font.family: Theme.fontFamily
                font.pixelSize: Theme.sizeBody
            }
        }

        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: control.clearCategoryRequested()
        }
    }

    TextInput {
        id: input
        objectName: "searchInput"
        anchors.left: activeFilterChip.right
        anchors.leftMargin: Theme.spaceMd
        anchors.right: parent.right
        anchors.rightMargin: Theme.spaceLg
        anchors.verticalCenter: parent.verticalCenter
        color: Theme.text
        font.family: Theme.displayFamily
        font.pixelSize: Theme.sizeInput
        selectionColor: control.accentColor
        selectedTextColor: "#0B0C0F"
        clip: true

        Keys.onPressed: (event) => {
            if (event.key === Qt.Key_Backtab
                    || (event.key === Qt.Key_Tab && (event.modifiers & Qt.ShiftModifier))) {
                control.cycleCategory(-1)
                event.accepted = true
            } else if (event.key === Qt.Key_Tab) {
                control.cycleCategory(1)
                event.accepted = true
            } else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                    && (event.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))) {
                control.acceptedWithModifiers(event.modifiers)
                event.accepted = true
            } else if (event.key === Qt.Key_P && (event.modifiers & Qt.ControlModifier)
                    && !(event.modifiers & (Qt.AltModifier | Qt.ShiftModifier))) {
                control.pinToggleRequested()
                event.accepted = true
            } else if ((event.modifiers & Qt.AltModifier)
                    && !(event.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))
                    && event.key >= Qt.Key_1 && event.key <= Qt.Key_6) {
                control.quickApplyIndexRequested(event.key - Qt.Key_1)
                event.accepted = true
            } else if (event.key === Qt.Key_Backspace && input.text.length === 0 && control.hasFilter) {
                control.clearCategoryRequested()
                event.accepted = true
            }
        }
        Keys.onDownPressed: control.moveSelection(1)
        Keys.onUpPressed: control.moveSelection(-1)
        Keys.onEscapePressed: control.dismissed()
        onAccepted: control.accepted()
    }

    Text {
        objectName: "searchPlaceholder"
        anchors.left: input.left
        anchors.right: input.right
        anchors.verticalCenter: input.verticalCenter
        visible: input.text.length === 0
        text: i18n.t("search_placeholder") + i18n.retranslate
        color: Theme.textFaint
        font.family: Theme.fontFamily
        font.pixelSize: Theme.sizeBody + 1
        elide: Text.ElideRight
    }
}
