
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes

Item {
    id: home
    required property EllaTokens tokens

    signal searchRequested()
    signal askRequested(string question)
    signal addSources()
    signal providerSettings()
    signal openLibrary()
    signal openWorkspace()
    signal openActivity()
    signal resumeConversation(string id)
    signal reviewMemory()
    readonly property var pending: assistantCoordinator.memorySuggestions.filter(s => s.status==="pending")
    readonly property var openTasks: personalWorkspace.tasks.filter(t => t.status!=="done")
    readonly property var unread: personalWorkspace.notices.filter(n => !n.seen)
    signal openOverview()
    signal openSource(int fileId)

    property var recent: []
    property real orbPhase: 0
    readonly property bool animateOrb: visible && !tokens.reducedMotion
    readonly property real orbDrift: Math.sin(orbPhase * 2 * Math.PI)
    readonly property real orbLight: (1 - Math.cos(orbPhase * 2 * Math.PI)) / 2

    NumberAnimation on orbPhase {
        running: home.animateOrb
        from: 0
        to: 1
        duration: 12000
        loops: Animation.Infinite
        onStopped: home.orbPhase = 0
    }
    property date now: new Date()
    readonly property string greeting: {
        const hour = now.getHours()
        const timeOfDay = hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening"
        return "Good " + timeOfDay + ", " + assistantCoordinator.preferences.displayName + "."
    }

    function refreshRecent() { recent = fileListModel.recentOpenedSources(2) }
    function submit() {
        const question = prompt.text.trim()
        if (question && !assistantCoordinator.active) askRequested(question)
    }

    Component.onCompleted: refreshRecent()
    Connections {
        target: libraryService
        function onChanged() { home.refreshRecent() }
    }
    Timer { interval: 60000; repeat: true; running: home.visible; onTriggered: home.now = new Date() }

    Shape {
        visible: home.tokens.darkMode
        anchors.horizontalCenter: parent.horizontalCenter
        y: -205
        width: Math.min(parent.width, 850)
        height: 850
        opacity: 0.68 + home.orbLight * 0.12
        ShapePath {
            strokeWidth: 0
            fillGradient: RadialGradient {
                centerX: home.width < 850 ? home.width / 2 : 425
                centerY: 425
                centerRadius: 420
                focalX: centerX
                focalY: centerY
                GradientStop { position: 0; color: "#672139" }
                GradientStop { position: 0.48; color: "#3b112b" }
                GradientStop { position: 1; color: "#00180d19" }
            }
            startX: 0; startY: 0
            PathLine { x: Math.min(home.width, 850); y: 0 }
            PathLine { x: Math.min(home.width, 850); y: 850 }
            PathLine { x: 0; y: 850 }
            PathLine { x: 0; y: 0 }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                width: Math.min(scroll.availableWidth - 72, 1000)
                x: Math.round((scroll.availableWidth - width) / 2)
                spacing: 15

                Item {
                    Layout.alignment: Qt.AlignHCenter
                    id: orbStage
                    readonly property real orbSize: Math.min(334, Math.max(174, home.height * 0.40))
                    Layout.preferredWidth: orbSize
                    Layout.preferredHeight: orbSize

                    Item {
                        id: floatingOrb
                        anchors.centerIn: parent
                        anchors.verticalCenterOffset: -6 * home.orbDrift
                        width: orbStage.orbSize
                        height: width

                        Image {
                            anchors.fill: parent
                            source: "assets/botanical-orb.png"
                            sourceSize.width: 720
                            sourceSize.height: 720
                            fillMode: Image.PreserveAspectFit
                        }

                        // Move a soft specular reflection along the glass without distorting the ferns.
                        Shape {
                            id: reflection
                            width: floatingOrb.width * 0.19
                            height: width
                            readonly property real angle: (-133 + 25 * home.orbLight) * Math.PI / 180
                            x: floatingOrb.width * (0.49 + 0.404 * Math.cos(angle)) - width / 2
                            y: floatingOrb.height * (0.478 + 0.404 * Math.sin(angle)) - height / 2
                            rotation: angle * 180 / Math.PI + 90
                            transform: Scale { origin.x: reflection.width / 2; origin.y: reflection.height / 2; yScale: 0.24 }
                            opacity: home.animateOrb ? 0.12 + 0.48 * home.orbLight : 0
                            ShapePath {
                                strokeWidth: 0
                                fillGradient: RadialGradient {
                                    centerX: reflection.width / 2
                                    centerY: reflection.height / 2
                                    centerRadius: reflection.width / 2
                                    focalX: centerX
                                    focalY: centerY
                                    GradientStop { position: 0; color: "#fff3e0" }
                                    GradientStop { position: 0.34; color: "#b2ffcfb8" }
                                    GradientStop { position: 1; color: "#00ffcfb8" }
                                }
                                startX: 0; startY: 0
                                PathLine { x: reflection.width; y: 0 }
                                PathLine { x: reflection.width; y: reflection.height }
                                PathLine { x: 0; y: reflection.height }
                                PathLine { x: 0; y: 0 }
                            }
                        }
                    }
                }

                Label {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: home.greeting
                    color: home.tokens.textPrimary
                    font.family: home.tokens.greetingFamily
                    font.pixelSize: Math.min(55, Math.round(home.width / 20))
                    font.weight: Font.Medium
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.topMargin: 6
                    implicitHeight: composeLayout.implicitHeight + 26
                    radius: 22
                    color: home.tokens.panelSoft
                    border.color: prompt.activeFocus ? home.tokens.accent : home.tokens.accentBorder
                    ColumnLayout {
                        id: composeLayout
                        anchors.fill: parent
                        anchors.margins: 13
                        spacing: 7
                        TextField {
                            id: prompt
                            Layout.fillWidth: true
                            Layout.preferredHeight: 46
                            font.pixelSize: 22
                            color: home.tokens.textPrimary
                            placeholderText: "Ask ELLA…"
                            placeholderTextColor: home.tokens.textSecondary
                            Accessible.name: "Ask ELLA about your library"
                            background: Item {}
                            onAccepted: home.submit()
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 9
                            EllaButton {
                                tokens: home.tokens
                                text: "+"
                                Accessible.name: "Add sources"
                                onClicked: home.addSources()
                            }
                            EllaButton {
                                tokens: home.tokens
                                text: {
                                    if (assistantService.simulationMode) return "Set up provider"
                                    const mode = assistantService.configuration.mode || "Assistant"
                                    return mode.charAt(0).toUpperCase() + mode.slice(1) + "  ⌄"
                                }
                                Accessible.name: "Assistant provider settings"
                                radiusValue: 20
                                onClicked: home.providerSettings()
                            }
                            Item { Layout.fillWidth: true }
                            EllaButton {
                                tokens: home.tokens
                                text: "↑"
                                Accessible.name: "Ask ELLA"
                                tone: "primary"
                                radiusValue: 20
                                font.pixelSize: 23
                                enabled: prompt.text.trim().length > 0 && !assistantCoordinator.active
                                onClicked: home.submit()
                            }
                        }
                    }
                }

                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: Math.max(18, home.width * 0.04)
                    ActionButton { iconGlyph: "\uE787"; text: "My day"; onClicked: day.open() }
                    ActionButton { iconGlyph: "\uE721"; text: "Research"; onClicked: home.openLibrary() }
                    ActionButton { iconGlyph: "\uECA5"; text: "Run a task"; onClicked: home.openWorkspace() }
                }

                RowLayout {
                    Layout.fillWidth: true
                    ActionButton { text: personalWorkspace.current.name+" · "+home.openTasks.length+" open"; onClicked: home.openWorkspace() }
                    ActionButton { visible: home.unread.length>0; text: home.unread.length+" reminders"; onClicked: day.open() }
                    ActionButton { visible: home.pending.length>0; text: home.pending.length+" to review"; onClicked: home.reviewMemory() }
                    ActionButton { visible: executionService.active; text: "Run "+executionService.progress+"%"; onClicked: home.openWorkspace() }
                    Item { Layout.fillWidth: true }
                    ActionButton { visible: assistantCoordinator.conversations.length>0; enabled: !assistantCoordinator.active; text: "Resume chat"; onClicked: home.resumeConversation(assistantCoordinator.conversations[0].id) }
                }
                Label {
                    Layout.fillWidth: true; textFormat: Text.PlainText; elide: Text.ElideRight
                    visible: home.openTasks.length>0; color: home.tokens.textSecondary
                    text: home.openTasks.length ? "Next · "+home.openTasks[0].title+"  "+home.openTasks[0].deadline : ""
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 11
                    spacing: 5
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: "Recently opened"
                            color: home.tokens.textPrimary
                            font.pixelSize: 19
                            font.bold: true
                        }
                        ActionButton { text: "Library overview"; onClicked: home.openOverview() }
                    }
                    Label {
                        visible: home.recent.length === 0
                        text: "Open a source in your library to see it here."
                        color: home.tokens.textSecondary
                        bottomPadding: 12
                    }
                    Repeater {
                        model: home.recent
                        delegate: ItemDelegate {
                            id: recentRow
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: 42
                            text: modelData.title || modelData.name || "Untitled"
                            background: Rectangle {
                                color: recentRow.hovered ? home.tokens.panelMuted : "transparent"
                                Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: home.tokens.border }
                                Rectangle { x: 0; anchors.verticalCenter: parent.verticalCenter; width: 4; height: 22; radius: 2; color: home.tokens.accent }

                            }
                            onClicked: home.openSource(Number(modelData.fileId || modelData.id))
                        }
                    }
                }
                Item { Layout.preferredHeight: 16 }
            }
        }
    }

    Dialog {
        id: day
        anchors.centerIn: Overlay.overlay
        modal: true
        width: Math.min(440, home.width - 48)
        title: "My day"
        standardButtons: Dialog.Close
        contentItem: ColumnLayout {
            Label { text: Qt.formatDate(home.now, "dddd, MMMM d"); font.bold: true; color: home.tokens.textPrimary }
            Repeater {
                model: home.openTasks.slice(0,5)
                delegate: Label { required property var modelData; Layout.fillWidth: true; text: (modelData.deadline || "Undated")+" · "+modelData.title; color: home.tokens.textPrimary; textFormat: Text.PlainText; elide: Text.ElideRight }
            }
            Repeater {
                model: home.unread.slice(0,3)
                delegate: Label { required property var modelData; Layout.fillWidth: true; text: modelData.body; maximumLineCount: 2; color: home.tokens.accent; textFormat: Text.PlainText; wrapMode: Text.Wrap; elide: Text.ElideRight }
            }
            EllaButton { tokens: home.tokens; text: "Open workspace"; onClicked: { day.close(); home.openWorkspace() } }
            EllaButton { tokens: home.tokens; text: "View activity"; onClicked: { day.close(); home.openActivity() } }
        }
    }

    component ActionButton: EllaButton {
        id: action
        property string iconGlyph: ""
        contentItem: RowLayout {
            spacing: 10
            Label { visible: action.iconGlyph !== ""; text: action.iconGlyph; font.family: "Segoe MDL2 Assets"; font.pixelSize: 20; color: home.tokens.accent }
            Label { text: action.text; font.pixelSize: 16; color: home.tokens.textPrimary }
        }
        tokens: home.tokens
        fillColor: hovered || down ? tokens.panelMuted : "transparent"
        borderLine: "transparent"
    }
}
