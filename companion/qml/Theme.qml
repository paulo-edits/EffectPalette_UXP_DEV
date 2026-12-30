pragma Singleton
import QtQuick

QtObject {
    // ---- surfaces -------------------------------------------------------------
    readonly property color surface:        "#101114"
    readonly property color surfaceRaised:  "#15161A"
    readonly property color surfaceOverlay: "#1D1F26"
    readonly property color border:         "#262831"
    readonly property color borderSubtle:   "#1D1F26"

    // ---- text -----------------------------------------------------------------
    readonly property color text:      "#F2F4F7"
    readonly property color textMuted: "#8E94A0"
    readonly property color textFaint: "#5E6470"

    // ---- semantic -------------------------------------------------------------
    readonly property color accent:  "#38BDF8"
    readonly property color success: "#34D399"
    readonly property color warning: "#FBBF24"
    readonly property color offline: "#717784"
    readonly property color danger:  "#F87171"

    // ---- spacing scale --------------------------------------------------------
    readonly property int spaceXs: 4
    readonly property int spaceSm: 6
    readonly property int spaceMd: 10
    readonly property int spaceLg: 14
    readonly property int spaceXl: 20

    // ---- controls -------------------------------------------------------------
    readonly property int iconButtonSize: 24

    // ---- radii (tight crisp corners, not pill-round and not harsh 0px) --------
    readonly property int radiusSm:   4
    readonly property int radiusMd:   5
    readonly property int radiusLg:   8
    readonly property int radiusPill: 6

    // ---- elevation ------------------------------------------------------------
    readonly property int   shadowMargin:  20
    readonly property int   shadowBlur:    18
    readonly property int   shadowOffsetY: 5
    readonly property color shadowColor:   "#8C000000"

    // ---- type (Cal Sans display + Google Sans Flex body; zero monospace) ------
    readonly property string displayFamily: "Cal Sans"
    readonly property string fontFamily:    "Google Sans Flex"
    readonly property int sizeCaption: 11
    readonly property int sizeSmall:   11
    readonly property int sizeBody:    12
    readonly property int sizeInput:   15
    readonly property int sizeTitle:   14
    readonly property int sizeDisplay: 18

    // ---- motion (short fluid ~90-130ms) ---------------------------------------
    readonly property int durFast: 90
    readonly property int durBase: 130
    readonly property int durSlow: 190
    readonly property int easeStandard:  Easing.OutCubic
    readonly property int easeDecel:     Easing.OutQuint
    readonly property int easeOvershoot: Easing.OutBack
    readonly property int easeAccel:     Easing.InCubic

    readonly property int slideDistance: 8

    property bool animationsEnabled: true

    function selectionTint(c, alpha) {
        const achromatic = c.hslHue < 0
        return Qt.hsla(achromatic ? 0 : c.hslHue, achromatic ? 0 : 0.72, 0.62, alpha)
    }
}
