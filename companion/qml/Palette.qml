import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import "."

Window {
    id: root

    readonly property int shadowMargin: Theme.shadowMargin

    width: metrics.windowWidth + 2 * shadowMargin
    height: frame.height + 2 * shadowMargin
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint

    readonly property var themeProbe: Theme

    property alias searchText: searchField.text

    property color activeAccent: resultList.currentItem && resultList.visible
                                 ? resultList.currentItem.accent
                                 : metrics.accentFor(vm.activeCategory ? vm.activeCategory : "Todos")
    Behavior on activeAccent {
        enabled: Theme.animationsEnabled
        ColorAnimation { duration: Theme.durFast }
    }

    readonly property int shellExpandedHeight: content.implicitHeight - resultList.height
                                               - emptyState.height + metrics.resultsHeight

    signal dismissed()
    signal refreshRequested()
    signal applyRequested()
    signal applyWithPlacementRequested(string placement)
    signal quickApplyIndexRequested(int index)
    signal nestConfirmed(string name)
    signal nestCancelled()

    property alias nestPanelOpen: nestPanel.open

    function openNestPanel() {
        nestPanel.configure("nest_dialog_question", "nest_name_label", "nest_name_hint", "nest_confirm")
        nestPanel.open = true
        nestPanel.takeFocus()
    }
    function openPromptPanel(titleKey, labelKey, hintKey, confirmKey) {
        nestPanel.configure(titleKey, labelKey, hintKey, confirmKey)
        nestPanel.open = true
        nestPanel.takeFocus()
    }
    function closeNestPanel() { nestPanel.open = false }

    property bool shellVisible: false
    signal closeFinished()

    function playOpen() { closeTimer.stop(); shellVisible = true }
    function playClose() { shellVisible = false; closeTimer.restart() }

    Timer {
        id: closeTimer
        interval: Theme.animationsEnabled ? metrics.openAnimationMs : 0
        repeat: false
        onTriggered: root.closeFinished()
    }

    function focusSearch() { searchField.takeFocus() }
    readonly property bool searchHasFocus: searchField.inputHasFocus

    Binding { target: Theme; property: "animationsEnabled"; value: metrics.animationsEnabled }

    Item {
        id: frame
        objectName: "shellFrame"
        x: root.shadowMargin
        width: metrics.windowWidth
        height: shell.height

        state: root.shellVisible ? "shown" : "hidden"
        states: [
            State {
                name: "hidden"
                PropertyChanges { target: frame; y: root.shadowMargin + Theme.slideDistance; opacity: 0 }
            },
            State {
                name: "shown"
                PropertyChanges { target: frame; y: root.shadowMargin; opacity: 1 }
            }
        ]
        transitions: [
            Transition {
                from: "hidden"; to: "shown"
                enabled: Theme.animationsEnabled
                NumberAnimation { property: "y"; duration: metrics.openAnimationMs; easing.type: Theme.easeDecel }
                NumberAnimation { property: "opacity"; duration: metrics.openAnimationMs; easing.type: Theme.easeStandard }
            },
            Transition {
                from: "shown"; to: "hidden"
                enabled: Theme.animationsEnabled
                NumberAnimation { property: "y"; duration: metrics.openAnimationMs; easing.type: Theme.easeAccel }
                NumberAnimation { property: "opacity"; duration: metrics.openAnimationMs; easing.type: Theme.easeStandard }
            }
        ]

        RectangularShadow {
            objectName: "shellShadow"
            anchors.fill: shell
            radius: shell.radius
            blur: Theme.shadowBlur
            offset.y: Theme.shadowOffsetY
            color: Theme.shadowColor
        }

        Rectangle {
            id: shell
            width: parent.width
            height: content.implicitHeight
            radius: Theme.radiusLg
            color: Theme.surface
            border.width: 1
            border.color: Theme.border
            clip: true

            Behavior on height {
                enabled: Theme.animationsEnabled
                NumberAnimation { duration: Theme.durBase; easing.type: Theme.easeDecel }
            }

            Column {
                id: content
                width: parent.width

                SearchField {
                    id: searchField
                    objectName: "searchField"
                    width: parent.width
                    accentColor: root.activeAccent
                    activeCategory: vm.activeCategory ? vm.activeCategory : "Todos"
                    onAccepted: root.applyRequested()
                    onAcceptedWithModifiers: (mods) => root.applyWithPlacementRequested(
                        (mods & Qt.ControlModifier) ? "BOTH" : "END"
                    )
                    onMoveSelection: (delta) => vm.move_selection(delta)
                    onDismissed: root.dismissed()
                    onRefreshRequested: root.refreshRequested()
                    onCycleCategory: (step) => categoryBar.cycle(step)
                    onClearCategoryRequested: vm.select_category("Todos")
                    onPinToggleRequested: vm.toggle_pin_selected()
                    onQuickApplyIndexRequested: (idx) => root.quickApplyIndexRequested(idx)
                    onTextChanged: vm.set_query(text)
                }

                // Keyboard category cycling controller (hidden: no permanent 8-tab bar clutter).
                CategoryBar {
                    id: categoryBar
                    objectName: "categoryBar"
                    width: parent.width
                    activeCategory: vm.activeCategory ? vm.activeCategory : "Todos"
                    connectionState: vm.connectionState
                    onCategoryPicked: (category) => vm.select_category(category)
                }

                Rectangle {
                    visible: resultList.visible || emptyState.visible || nestPanel.open || footer.shown
                    width: parent.width
                    height: 1
                    color: Theme.borderSubtle
                }

                NestPanel {
                    id: nestPanel
                    objectName: "nestPanel"
                    width: parent.width
                    accentColor: root.activeAccent
                    onConfirmed: (name) => root.nestConfirmed(name)
                    onCancelled: root.nestCancelled()
                }

                ResultList {
                    id: resultList
                    objectName: "resultList"
                    width: parent.width
                    readonly property int fitHeight: count > 0
                        ? Math.min(metrics.resultsHeight, count * metrics.rowHeight + topMargin + bottomMargin)
                        : 0
                    height: !nestPanel.open && vm.viewState === "results" ? fitHeight : 0
                    visible: height > 0
                    model: vm.results
                    currentIndex: vm.selectedIndex
                    bottomMargin: footer.shown ? Theme.spaceSm : 0
                    onRowClicked: (index) => vm.set_selected_index(index)
                    onRowActivated: (index) => { vm.set_selected_index(index); root.applyRequested() }
                    onRowPinToggled: (index) => vm.toggle_pin_at(index)

                    Behavior on height {
                        enabled: Theme.animationsEnabled
                        NumberAnimation { duration: Theme.durBase; easing.type: Theme.easeDecel }
                    }
                }

                Item {
                    id: emptyState
                    objectName: "emptyState"
                    width: parent.width
                    height: visible ? 68 : 0
                    visible: !nestPanel.open && vm.viewState === "message"

                    Text {
                        anchors.centerIn: parent
                        text: i18n.t("no_results_helper") + i18n.retranslate
                        color: Theme.textFaint
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.sizeBody
                    }

                    Behavior on height {
                        enabled: Theme.animationsEnabled
                        NumberAnimation { duration: Theme.durBase; easing.type: Theme.easeDecel }
                    }
                }

                Item {
                    objectName: "listBottomSpacer"
                    width: parent.width
                    height: footer.shown ? 0 : (resultList.visible ? Theme.spaceSm : 0)
                }

                Footer {
                    id: footer
                    objectName: "footer"
                    width: parent.width
                    status: vm.statusOverride
                    busy: applyState.busy
                    applyPhase: applyState.state
                }
            }
        }
    }
}
