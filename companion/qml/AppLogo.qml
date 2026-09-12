import QtQuick
import "."

// The product mark: the palette's own prompt glyph on the indigo-to-violet tile.
Rectangle {
    width: 20; height: 20; radius: 6
    gradient: Gradient {
        GradientStop { position: 0; color: "#6A6FF0" }
        GradientStop { position: 1; color: "#9B6BF0" }
    }
    Text {
        anchors.centerIn: parent
        text: ">_"; color: "white"
        font.family: Theme.fontFamily; font.pixelSize: 9; font.bold: true
    }
}
