import QtQuick

QtObject {
    id: tokens

    property bool darkMode: false
    property bool reducedMotion: false

    readonly property string fontFamily: "Inter"
    readonly property string headingFamily: fontFamily
    readonly property string greetingFamily: "Lora"

    readonly property color bg: darkMode ? "#130e16" : "#faf4ed"
    readonly property color panel: darkMode ? "#251b29" : "#ffffff"
    readonly property color panelSoft: darkMode ? "#281a2a" : "#fcf7f2"
    readonly property color panelMuted: darkMode ? "#342639" : "#f3e7ec"

    readonly property color border: darkMode ? "#533547" : "#eadbe1"
    readonly property color borderSoft: darkMode ? "#805569" : "#cdb4bf"

    readonly property color textPrimary: darkMode ? "#f5eee6" : "#332231"
    readonly property color textSecondary: darkMode ? "#c8b6c5" : "#685363"
    readonly property color textMuted: darkMode ? "#c2a3ac" : "#75606e"

    readonly property color accent: darkMode ? "#ffa879" : "#8e2f5b"
    readonly property color accentHover: darkMode ? "#ffbb8a" : "#742047"
    readonly property color accentSoft: darkMode ? "#652045" : "#f5e0ea"
    readonly property color accentBorder: darkMode ? "#8e3b66" : "#d8a8bf"

    readonly property color successBg: "#e7f8ef"
    readonly property color successBorder: "#34c07a"
    readonly property color successText: "#166534"

    readonly property color warningBg: darkMode ? "#382526" : "#fff7e5"
    readonly property color warningBorder: "#f4c167"
    readonly property color warningText: darkMode ? "#ffd39b" : "#854d0e"

    readonly property color dangerBg: darkMode ? "#3b1b29" : "#fef1f1"
    readonly property color dangerBorder: "#ef7d7d"
    readonly property color dangerText: darkMode ? "#ffaea9" : "#b42318"

    readonly property color infoBg: "#e8f3fb"
    readonly property color infoBorder: "#84c5ee"
    readonly property color infoText: "#0f5f99"

    readonly property color sidebarA: darkMode ? "#1c141f" : "#f3e8e9"
    readonly property color sidebarB: panelSoft
    readonly property color sidebarC: border
    readonly property color sidebarText: textPrimary
    readonly property color sidebarMutedText: textSecondary
    readonly property color sidebarActiveBg: accentSoft
    readonly property color sidebarActiveBorder: accentBorder
    readonly property color sidebarActiveText: accent

    readonly property int radiusXs: 4
    readonly property int radiusSm: 8
    readonly property int radiusMd: 12
    readonly property int radiusLg: 16
    readonly property int radiusXl: 20

    readonly property int gapXs: 4
    readonly property int gapSm: 8
    readonly property int gapMd: 12
    readonly property int gapLg: 16
    readonly property int gapXl: 24

    readonly property int shadowSm: 4
    readonly property int shadowMd: 8
    readonly property int shadowLg: 12
}
