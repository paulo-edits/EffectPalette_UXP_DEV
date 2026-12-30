import QtQuick
import "."

// Headless keyboard category cycling controller. Categories are no longer shown as a
// permanent 8-tab bar; Tab / Shift+Tab cycle cleanly and active filters show inline
// inside SearchField.
Item {
    id: control

    property string activeCategory: "Todos"
    property string connectionState: "offline"
    signal categoryPicked(string category)

    readonly property var categories: ["Todos", "Video", "Audio", "Transicoes", "Presets", "Projeto", "Novo", "Favoritos"]
    readonly property int activeIndex: categories.indexOf(activeCategory)

    function cycle(step) {
        const count = categories.length
        const current = activeIndex >= 0 ? activeIndex : 0
        categoryPicked(categories[(current + step + count) % count])
    }

    implicitHeight: 0
    height: 0
    visible: false
}
