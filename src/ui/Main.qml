import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore

ApplicationWindow {
    id: window
    width: 1440
    height: 900
    minimumWidth: 1024
    minimumHeight: 720
    visible: true
    title: "ELLA — Your personal research library"
    color: theme.bg
    font.family: theme.fontFamily
    font.pixelSize: preferences.bodySize
    palette.window: theme.bg
    palette.base: theme.panel
    palette.button: theme.panelSoft
    palette.text: theme.textPrimary
    palette.windowText: theme.textPrimary
    palette.buttonText: theme.textPrimary
    palette.highlight: theme.accent
    palette.highlightedText: theme.darkMode ? "#27121f" : "#ffffff"

    Settings {
        id: preferences
        category: "Appearance"
        property bool botanicalDarkMode: true
        property string themeMode: ""
        property bool showRecentChats: true
        property int bodySize: 15
        property bool compact: false
        property bool reducedMotion: false
        property bool onboardingComplete: false
    }
    readonly property bool darkMode: applicationScreenshotMode ? applicationScreenshotDark : preferences.themeMode === "system"
        ? Qt.styleHints.colorScheme !== Qt.Light
        : (preferences.themeMode ? preferences.themeMode === "dark" : preferences.botanicalDarkMode)
    EllaTokens { id: theme; darkMode: window.darkMode; reducedMotion: preferences.reducedMotion }
    ProductivityDialog { id: productivityDialog; darkMode: window.darkMode }
    IntegrationsDialog { id: integrationsDialog; tokens: theme }
    // Unsaved input lives in this window only. Never add drafts to provider history.
    property var composerDrafts: ({})
    property string section: "home"
    property string sectionBeforeReader: "home"
    property string toastMessage: ""
    property bool undoAvailable: false


    function notify(message, undo) { toastMessage = message; undoAvailable = !!undo; toastTimer.restart() }
    function leaveCurrentPage() { return !stack.currentItem || !stack.currentItem.flushSave || stack.currentItem.flushSave() }
    function showHome() { if (!leaveCurrentPage()) return; section = "home"; stack.replace(homeComponent) }
    function showLibrary(query, mode, collectionId) {
        if (!leaveCurrentPage()) return
        section = mode || "library"
        stack.replace(browserComponent, {initialSearchText: query || "", viewMode: mode || "library", selectedCollectionId: collectionId === undefined ? -1 : collectionId})
    }
    function showNotes(fileId) {
        if (!leaveCurrentPage()) return
        section = "notes"
        stack.replace(notesComponent, {initialNoteId: fileId === undefined ? -1 : fileId})
    }
    function showSettings(category) { if (!leaveCurrentPage()) return; section = category === "automations" ? "automations" : "settings"; stack.replace(settingsComponent, {initialCategory: category || "appearance"}) }
    function showTask(title) {
        if (!leaveCurrentPage()) return
        section = "execution"
        stack.replace(executionComponent, {taskTitle:title})
    }
    function showExecution(draft) { if (!leaveCurrentPage()) return; section = "execution"; stack.replace(executionComponent, {initialDraft: draft || ({})}) }
    function showAssistant(question, startNew, memory) {
        if (!leaveCurrentPage()) return
        if (startNew && !assistantCoordinator.active) assistantCoordinator.newConversation()
        section = "assistant"
        stack.replace(assistantComponent, { initialQuestion: question || "", focusComposer: !!startNew, showMemoryOnOpen: !!memory })
    }
    function showLibraryOverview() {
        if (!leaveCurrentPage()) return
        section = "library"
        stack.replace(libraryOverviewComponent)
    }
    function openCommands() {
        commandSearch.clear()
        commands.open()
        commandSearch.forceActiveFocus()
    }
    function openReader(fileId, anchor) {
        const details = fileListModel.getDetailsById(fileId)
        if (!details.id) { notify("This source is no longer in the library."); return }
        if (fileListModel.isEllaNoteFileId(fileId)) { showNotes(fileId); return }
        fileListModel.trackRetrievalEvent("result_opened", "", fileId, 0, "", "{}")
        if (section !== "reader") sectionBeforeReader = section
        stack.push(readerComponent, {fileDetails: details, initialAnchor: anchor || ({})})
        section = "reader"
    }

    Component.onCompleted: {
        if (applicationScreenshotMode) {
            if (applicationStartupPage === "onboarding") welcome.open()
            else if (applicationStartupPage === "library") showLibrary("", "library")
            else if (applicationStartupPage === "notes") showNotes()
            else if (applicationStartupPage === "settings") showSettings()
            else if (applicationStartupPage === "workspace") showExecution()
            else if (applicationStartupPage === "tasks") { showExecution(); stack.currentItem.editFirstTask() }
            else if (applicationStartupPage === "runs") { showExecution(); stack.currentItem.reviewRun() }
            else if (applicationStartupPage === "chats") { showAssistant(); stack.currentItem.browseChats() }
            else if (applicationStartupPage === "sources") { showAssistant(); stack.currentItem.browseSources() }
            else if (applicationStartupPage === "routines") { showExecution(); stack.currentItem.openRoutines() }
            else if (applicationStartupPage === "projects") { showExecution(); stack.currentItem.manageProjects() }
            else if (applicationStartupPage === "files") productivityDialog.open()
            else if (applicationStartupPage === "connections") integrationsDialog.open()
            else if (applicationStartupPage === "memory") showAssistant("",false,true)
            else if (applicationStartupPage === "assistant") {
                const conversations = assistantCoordinator.conversations
                if (conversations.length > 0) assistantCoordinator.openConversation(conversations[0].id)
                showAssistant()
            }
            else if (applicationStartupPage === "reader" && applicationStartupFileId >= 0) openReader(applicationStartupFileId, ({}))
        } else if (!preferences.onboardingComplete) welcome.open()
    }
    onClosing: function(close) { if (!leaveCurrentPage()) close.accepted = false }

    RowLayout {
        anchors.fill: parent; spacing: 0
        Rectangle {
            Layout.preferredWidth: Math.min(264, Math.max(188, Math.round(window.width * 0.185)))
            Layout.fillHeight: true
            color: theme.sidebarA
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 16; spacing: 8
                Item { Layout.preferredHeight: 8 }
                RowLayout {
                    Layout.leftMargin: 10
                    spacing: 14
                    Canvas {
                        Layout.preferredWidth: 52
                        Layout.preferredHeight: 32
                        onPaint: {
                            const ctx = getContext("2d")
                            ctx.clearRect(0, 0, width, height)
                            const ribbon = ctx.createLinearGradient(3, 0, 49, 32)
                            ribbon.addColorStop(0, "#ff9d52")
                            ribbon.addColorStop(0.5, "#d45150")
                            ribbon.addColorStop(1, "#8d225f")
                            ctx.strokeStyle = ribbon
                            ctx.lineWidth = 5
                            ctx.lineCap = "round"
                            ctx.beginPath()
                            ctx.moveTo(26, 16)
                            ctx.bezierCurveTo(14, 3, 4, 4, 4, 16)
                            ctx.bezierCurveTo(4, 28, 14, 29, 26, 16)
                            ctx.bezierCurveTo(38, 3, 48, 4, 48, 16)
                            ctx.bezierCurveTo(48, 28, 38, 29, 26, 16)
                            ctx.stroke()
                        }
                    }
                    Label { text: "ELLA"; color: theme.textPrimary; font.pixelSize: 24; font.letterSpacing: 7; font.bold: true }
                }
                Item { Layout.preferredHeight: 17 }
                EllaButton { tokens: theme; text: "+  New chat"; radiusValue: 22; Layout.fillWidth: true; fillColor: theme.panelMuted; borderLine: "transparent"; enabled: !assistantCoordinator.active; onClicked: window.showAssistant("", true) }
                Item { Layout.preferredHeight: 15 }
                ScrollView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    contentWidth: availableWidth
                    clip: true
                    ColumnLayout {
                        width: parent.width
                        spacing: 4
                        NavRow { title: "Home"; glyph: "\uE80F"; selected: window.section === "home"; onClicked: window.showHome() }
                        NavRow { title: "Assistant"; glyph: "\uE734"; selected: window.section === "assistant"; onClicked: window.showAssistant() }
                        NavRow { title: "Library"; glyph: "\uE82D"; selected: ["library", "favorites", "collections", "notes", "reader"].indexOf(window.section) >= 0; onClicked: window.showLibrary("") }
                        NavRow { title: "Workspace"; glyph: "\uECA5"; selected: window.section === "execution"; onClicked: window.showExecution() }
                        NavRow { title: "Routines"; glyph: "\uE945"; selected: false; onClicked: { window.showExecution(); if (stack.currentItem.openRoutines) stack.currentItem.openRoutines() } }
                        NavRow { title: "File tools"; glyph: "\uE8B7"; selected: false; onClicked: productivityDialog.open() }
                        NavRow { title: "Connections"; glyph: "\uE715"; selected: false; onClicked: integrationsDialog.open() }
                        Label {
                            text: "Recent"
                            visible: preferences.showRecentChats && assistantCoordinator.conversations.length > 0
                            Layout.topMargin: 24; Layout.bottomMargin: 5; Layout.leftMargin: 9
                            color: theme.textSecondary
                        }
                        Repeater {
                            model: preferences.showRecentChats ? assistantCoordinator.conversations.slice(0, 6) : []
                            delegate: NavRow {
                                required property var modelData
                                title: modelData.title || "Untitled conversation"
                                glyph: "\uE8BD"
                                selected: window.section === "assistant" && modelData.id === assistantCoordinator.currentConversationId
                                enabled: !assistantCoordinator.active
                                onClicked: {
                                    if (!window.leaveCurrentPage()) return
                                    assistantCoordinator.openConversation(modelData.id)
                                    if (window.section !== "assistant") window.showAssistant()
                                }
                            }
                        }
                    }
                }
                NavRow { title: "Settings"; glyph: "\uE713"; selected: window.section === "settings"; onClicked: window.showSettings() }
                Rectangle { Layout.fillWidth: true; height: 1; color: theme.border }
                NavRow { title: assistantCoordinator.preferences.displayName; glyph: assistantCoordinator.preferences.displayName.slice(0,1).toUpperCase(); profile: true; onClicked: window.showSettings("general") }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 72
                EllaButton {
                    anchors.centerIn: parent
                    width: Math.min(650, parent.width - 135)
                    tokens: theme
                    radiusValue: 22
                    text: "Search anything"
                    onClicked: window.openCommands()
                    contentItem: RowLayout {
                        Label { text: "\uE721"; font.family: "Segoe MDL2 Assets"; color: theme.textPrimary; font.pixelSize: 18 }
                        Label { text: "Search anything"; Layout.fillWidth: true; color: theme.textSecondary; Layout.leftMargin: 8; font.pixelSize: 16 }
                        Label { text: "Ctrl K"; color: theme.textSecondary; font.pixelSize: 13 }
                    }
                }
                EllaButton {
                    anchors.right: parent.right; anchors.rightMargin: 19; anchors.verticalCenter: parent.verticalCenter
                    tokens: theme
                    text: "\uEA8F"
                    Accessible.name: "Open activity"
                    font.family: "Segoe MDL2 Assets"
                    font.pixelSize: 21
                    fillColor: "transparent"; borderLine: "transparent"
                    onClicked: activity.open()
                }
            }
            StackView {
                id: stack
                Layout.fillWidth: true; Layout.fillHeight: true
                initialItem: homeComponent
                pushEnter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: preferences.reducedMotion ? 0 : 140 } }
                pushExit: Transition { }
                popEnter: Transition { }
                popExit: Transition { }
                replaceEnter: Transition { }
                replaceExit: Transition { }
            }
        }
    }

    component NavRow: ItemDelegate {
        id: nav
        required property string title
        required property string glyph
        property bool selected: false
        property bool profile: false
        Layout.fillWidth: true
        implicitHeight: preferences.compact ? 38 : 46
        Accessible.name: title
        background: Rectangle {
            radius: 9
            color: nav.selected ? theme.accentSoft : (nav.hovered ? theme.panelMuted : "transparent")
            border.color: nav.activeFocus ? theme.accent : "transparent"
        }
        contentItem: RowLayout {
            spacing: 14
            Rectangle {
                Layout.preferredWidth: 25; Layout.preferredHeight: 25
                radius: 13
                color: nav.profile ? theme.accent : "transparent"
                Label {
                    anchors.centerIn: parent
                    text: nav.glyph
                    font.family: nav.profile ? theme.fontFamily : "Segoe MDL2 Assets"
                    font.pixelSize: nav.profile ? 15 : 19
                    color: nav.profile ? "#24131e" : (nav.selected ? theme.accent : theme.textPrimary)
                }
            }
            Label { Layout.fillWidth: true; text: nav.title; textFormat: Text.PlainText; elide: Text.ElideRight; color: theme.textPrimary; font.pixelSize: preferences.bodySize + 1 }
        }
    }
    Component { id: homeComponent
        DuskHome {
            tokens: theme
            onSearchRequested: window.openCommands()
            onResumeConversation: function(id) { assistantCoordinator.openConversation(id); window.showAssistant() }
            onReviewMemory: window.showAssistant("",false,true)
            onAskRequested: function(question) { window.showAssistant(question, true) }
            onAddSources: importer.openChooser()
            onProviderSettings: window.showSettings()
            onOpenLibrary: window.showLibrary("")
            onOpenWorkspace: window.showExecution()
            onOpenActivity: activity.open()
            onOpenOverview: window.showLibraryOverview()
            onOpenSource: function(fileId) { window.openReader(fileId) }
        }
    }
    Component { id: libraryOverviewComponent; HomePage { darkMode: window.darkMode; onSearchRequested: function(query) { window.showLibrary(query) } onOpenSource: function(id) { window.openReader(id) } onOpenNotes: function(id) { window.showNotes(id) } onAddSources: importer.openChooser() } }
    Component { id: browserComponent; BrowserPage { darkMode: window.darkMode; onOpenTab: function(tab) { if (tab === "notes") window.showNotes(); else window.showLibrary("", tab) }; onRequestOpenReader: function(id, anchor) { window.openReader(id, anchor) } onAddSources: importer.openChooser(); onImportPathsRequested: function(paths) { importer.prepare(paths) } onNotify: function(message, undo) { window.notify(message, undo) } } }
    Component { id: readerComponent; ReaderPage { darkMode: window.darkMode; navigationStack: stack; onRequestBack: { stack.pop(); window.section = window.sectionBeforeReader } onSourceNoteCreated: function(id) { window.showNotes(id) } onOpenRelatedSource: function(id, anchor) { window.openReader(id, anchor) } } }
    Component { id: notesComponent; NotesPage { darkMode: window.darkMode; onOpenSource: function(id) { window.openReader(id) } onNotify: function(message) { window.notify(message) } } }
    Component { id: settingsComponent; SettingsPage { darkMode: window.darkMode; reducedMotion: preferences.reducedMotion
        themeMode: preferences.themeMode || (preferences.botanicalDarkMode ? "dark" : "light")
        bodySize: preferences.bodySize; compact: preferences.compact; showRecentChats: preferences.showRecentChats
        onOpenMemory: window.showAssistant("", false, true)
        onThemeRequested: function(mode) { preferences.themeMode = mode }
        onBodySizeRequested: function(size) { preferences.bodySize = size }
        onCompactRequested: function(value) { preferences.compact = value }
        onRecentChatsRequested: function(value) { preferences.showRecentChats = value } onReducedMotionRequested: function(value) { preferences.reducedMotion = value } onAddSources: importer.openChooser(); onNotify: function(message) { window.notify(message) } } }
    Component {
        id: executionComponent
        ExecutionPage {
            darkMode: window.darkMode
            onExportReport: function(title,body) { productivityDialog.openDraft(title,body) }
        }
    }
    Component { id: assistantComponent; AssistantPage {
        darkMode: window.darkMode
        pendingInputs: window.composerDrafts
        onImportPathsRequested: function(paths) { importer.prepare(paths) }
        onPrepareTask: function(title) { window.showTask(title) }
        onShowProject: window.showExecution()
        onManageProject: function(request) {
            window.showExecution()
            if (stack.currentItem.manageProjects) stack.currentItem.manageProjects(request)
        }
        onExportAnswer: function(title,body) { if (body) productivityDialog.openDraft(title,body); else productivityDialog.open() }
        onPrepareCommunication: function(kind,source) { integrationsDialog.prepareDraft(kind,source) }
         onAddSources: importer.openChooser(); onOpenSource: function(fileId, anchor) { window.openReader(fileId, anchor) } onOpenSettings: window.showSettings(); onExecutionDraftRequested: function(draft) { window.showExecution(draft) } } }

    ImportDialog { id: importer; darkMode: window.darkMode; onImportStarted: { preferences.onboardingComplete = true; activity.open() } }
    ActivityDrawer { id: activity; darkMode: window.darkMode; width: Math.min(440, window.width * 0.6); height: window.height; edge: Qt.RightEdge }
    Timer { id: toastTimer; interval: 9000; onTriggered: window.toastMessage = "" }
    Rectangle {
        z: 50; visible: window.toastMessage !== ""
        anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter; anchors.bottomMargin: 24
        width: Math.min(680, window.width - 80); height: toastRow.implicitHeight + 24; radius: 12; color: theme.textPrimary
        RowLayout {
            id: toastRow; anchors.fill: parent; anchors.margins: 12
            Label { Layout.fillWidth: true; text: window.toastMessage; color: theme.panel; wrapMode: Text.WordWrap }
            Button { visible: window.undoAvailable; text: "Undo"; onClicked: { libraryService.undoRemoval(); window.toastMessage = "" } }
            Button { text: "×"; Accessible.name: "Dismiss notification"; onClicked: window.toastMessage = "" }
        }
    }
    Shortcut { sequence: "Ctrl+Shift+A"; onActivated: if (!assistantCoordinator.active) window.showAssistant("",true) }
    Shortcut { sequence: "Ctrl+Shift+W"; onActivated: window.showExecution() }
    Shortcut { sequence: "Ctrl+K"; onActivated: window.openCommands() }
    Shortcut { sequence: "Ctrl+F"; onActivated: { window.showLibrary(""); if (stack.currentItem.focusSearch) stack.currentItem.focusSearch() } }
    Shortcut { sequence: "Ctrl+N"; onActivated: { window.showNotes(); if (stack.currentItem.createNote) stack.currentItem.createNote() } }
    Shortcut { sequence: "Ctrl+O"; onActivated: importer.openChooser() }
    Shortcut { sequence: "Alt+Left"; onActivated: { if (stack.depth > 1) { stack.pop(); if (window.section === "reader") window.section = window.sectionBeforeReader } } }
    Dialog {
        id: commands; modal: true; anchors.centerIn: Overlay.overlay; width: 540; title: "Go anywhere"
        background: Rectangle { radius: 16; color: theme.panel; border.color: theme.border }
        contentItem: ColumnLayout {
            EllaTextField { id: commandSearch; tokens: theme; Layout.fillWidth: true; placeholderText: "Search commands…"; onAccepted: { window.showLibrary(text); commands.close() } }
            Repeater {
                model: [{label:"New chat",key:"Ctrl+Shift+A",action:"chat"},
                        {label:"Projects and tasks",key:"Ctrl+Shift+W",action:"workspace"},
                        {label:"Drafts and connections",key:"",action:"drafts"},
                        {label:"Organize files and create documents",key:"",action:"files"},
                        {label:"Review memory",key:"",action:"memory"},{label:"Search your library",key:"Ctrl+F",action:"library"},{label:"Add sources",key:"Ctrl+O",action:"import"},{label:"New note",key:"Ctrl+N",action:"note"},{label:"Scan watched folders",key:"",action:"scan"},{label:"Appearance and settings",key:"",action:"settings"}]
                delegate: ItemDelegate {
                    required property var modelData
                    Layout.fillWidth: true; visible: modelData.label.toLowerCase().indexOf(commandSearch.text.toLowerCase()) >= 0
                    text: modelData.label + (modelData.key ? "     " + modelData.key : "")
                    onClicked: {
                        commands.close()
                        if (modelData.action === "import") importer.openChooser()
                        else if (modelData.action === "workspace") window.showExecution()
                        else if (modelData.action === "chat") window.showAssistant("",true)
                        else if (modelData.action === "memory") window.showAssistant("",false,true)
                        else if (modelData.action === "drafts") integrationsDialog.open()
                        else if (modelData.action === "files") productivityDialog.open()
                        else if (modelData.action === "note") { window.showNotes(); if (stack.currentItem.createNote) stack.currentItem.createNote() }
                        else if (modelData.action === "scan") { libraryService.scanNow(); activity.open() }
                        else if (modelData.action === "settings") window.showSettings()
                        else window.showLibrary("")
                    }
                }
            }
        }
    }
    Dialog {
        id: welcome; modal: true; anchors.centerIn: Overlay.overlay; width: 570; title: "Welcome to your quieter library"
        background: Rectangle { radius: 18; color: theme.panel; border.color: theme.border }
        contentItem: ColumnLayout {
            spacing: 20
            Label { Layout.fillWidth: true; text: "Find what you already know."; color: theme.textPrimary; font.pixelSize: 28; font.bold: true; wrapMode: Text.WordWrap }
            Label { Layout.fillWidth: true; text: "Connect folders of papers, documents and notes. ELLA makes them searchable and helps you keep the useful parts."; color: theme.textSecondary; font.pixelSize: 15; wrapMode: Text.WordWrap }
            Label { Layout.fillWidth: true; text: "1   Choose your folders\n2   Review files and exclusions\n3   Start building your library"; color: theme.textPrimary; lineHeight: 1.7 }
            Label { Layout.fillWidth: true; text: "Your original files stay where they are. Core search works offline, without an account."; color: theme.textSecondary; wrapMode: Text.WordWrap }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                EllaButton { tokens: theme; text: "Explore first"; onClicked: { preferences.onboardingComplete = true; welcome.close() } }
                EllaButton { tokens: theme; text: "Choose folders"; tone: "primary"; onClicked: { welcome.close(); importer.openChooser() } }
            }
        }
    }
}
