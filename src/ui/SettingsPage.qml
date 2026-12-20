import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

Page {
    id: root
    property bool darkMode: false
    property bool reducedMotion: false
    property var storage: ({})
    property var watched: []
    property var engineConfig: ({})
    property var assistantConfig: ({})
    property string initialCategory: "appearance"
    property string category: initialCategory
    property string themeMode: "dark"
    property int bodySize: 15
    property bool compact: false
    property bool showRecentChats: true
    signal themeRequested(string mode)
    signal bodySizeRequested(int size)
    signal compactRequested(bool compact)
    signal recentChatsRequested(bool show)
    signal reducedMotionRequested(bool value)
    signal openMemory()
    signal addSources()
    signal notify(string message)
    EllaTokens { id: theme; darkMode: root.darkMode; reducedMotion: root.reducedMotion }
    background: Rectangle { color: theme.bg }

    function refresh() {
        storage = workspaceService.storageStatus()
        watched = libraryService.watchedFolders()
        componentManager.refresh()
        engineConfig = executionService.configuration
        assistantConfig = assistantService.configuration
    }
    function bytes(value) {
        const amount = Number(value || 0)
        if (amount >= 1073741824) return (amount / 1073741824).toFixed(1) + " GB"
        if (amount >= 1048576) return (amount / 1048576).toFixed(1) + " MB"
        return (amount / 1024).toFixed(0) + " KB"
    }
    Component.onCompleted: refresh()
    Connections {
        target: workspaceService
        function onOperationFinished(result) {
            root.notify(result.ok ? (result.restartRequired ? "Restore checked. Restart ELLA to apply it." : "Library operation completed.") : (result.error || "Library operation failed."))
            root.refresh()
        }
    }
    Connections { target: libraryService; function onChanged() { root.refresh() } }
    Connections { target: componentManager; function onStateChanged() { if (componentManager.lastError) root.notify(componentManager.lastError) } }
    Connections { target: semanticSearchService; function onIndexFinished(ok, message) { root.notify(ok ? message : (message || "Could not build the semantic index.")); root.refresh() } }
    Connections { target: executionService; function onConfigurationChanged() { root.engineConfig = executionService.configuration } }
    Connections { target: assistantService; function onConfigurationChanged() { root.assistantConfig = assistantService.configuration } }

    FolderDialog { id: stateRootDialog; title: "Choose existing LocalForge state folder"; onAccepted: stateRootField.text = selectedFolder }
    FolderDialog { id: assetsRootDialog; title: "Choose LocalForge assets folder"; onAccepted: assetsRootField.text = selectedFolder }
    FileDialog { id: engineConfigDialog; title: "Choose optional LocalForge TOML configuration"; fileMode: FileDialog.OpenFile; nameFilters: ["TOML configuration (*.toml)"]; onAccepted: engineConfigField.text = selectedFile }

    FileDialog {
        id: backupDialog
        title: "Save private ELLA backup including chat and memory"
        fileMode: FileDialog.SaveFile
        nameFilters: ["ELLA library backup (*.ella-backup)"]
        defaultSuffix: "ella-backup"
        onAccepted: workspaceService.backupLibrary(selectedFile)
    }
    FileDialog {
        id: restoreDialog
        title: "Choose an ELLA library backup"
        fileMode: FileDialog.OpenFile
        nameFilters: ["ELLA library backup (*.ella-backup)"]
        onAccepted: workspaceService.restoreLibrary(selectedFile)
    }
    FileDialog {
        id: exportDialog
        title: "Export selected knowledge without assistant history"
        fileMode: FileDialog.SaveFile
        nameFilters: ["ELLA knowledge export (*.ella-export)"]
        defaultSuffix: "ella-export"
        onAccepted: workspaceService.exportKnowledge(selectedFile, exportNotes.checked,
                                                       exportAnnotations.checked, exportDocumentNotes.checked)
    }
    FileDialog {
        id: manifestDialog
        title: "Load an audited component catalogue"
        fileMode: FileDialog.OpenFile
        nameFilters: ["JSON catalogue (*.json)"]
        onAccepted: if (!componentManager.loadManifest(selectedFile)) root.notify(componentManager.lastError)
    }
    FileDialog {
        id: localComponentDialog
        property string componentId: ""
        title: "Choose an existing component"
        fileMode: FileDialog.OpenFile
        nameFilters: ["Component files (*.exe *.com *.bin)", "All files (*)"]
        onAccepted: if (!componentManager.useLocalPath(componentId, selectedFile)) root.notify(componentManager.lastError)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 30; anchors.rightMargin: 30
        anchors.bottomMargin: 22
        spacing: 22

        Label { text: "Settings"; font.pixelSize: 37; font.weight: Font.DemiBold; color: theme.textPrimary }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 30
            ScrollView {
                Layout.preferredWidth: root.width < 750 ? 140 : 200
                Layout.fillHeight: true
                contentWidth: availableWidth
                clip: true
                ColumnLayout {
                    width: parent.width
                    spacing: 3
                    Repeater {
                        model: [
                            {key:"general",label:"General"}, {key:"appearance",label:"Appearance"},
                            {key:"models",label:"AI & Models"}, {key:"intelligence",label:"Assistant preferences"}, {key:"automations",label:"Automations"},
                            {key:"integrations",label:"Integrations"}, {key:"storage",label:"Storage & Privacy"},
                            {key:"advanced",label:"Advanced"}, {key:"about",label:"About ELLA"}
                        ]
                        delegate: ItemDelegate {
                            id: categoryButton
                            required property var modelData
                            Layout.fillWidth: true; implicitHeight: 44
                            font.pixelSize: 16
                            contentItem: Label {
                                text: categoryButton.modelData.label
                                textFormat: Text.PlainText
                                font: categoryButton.font
                                color: theme.textPrimary
                                verticalAlignment: Text.AlignVCenter
                                elide: Text.ElideRight
                            }
                            background: Rectangle {
                                radius: 9
                                color: root.category === categoryButton.modelData.key ? theme.accentSoft : (categoryButton.hovered ? theme.panelMuted : "transparent")
                                border.color: categoryButton.activeFocus ? theme.accent : "transparent"
                            }
                            onClicked: root.category = modelData.key
                        }
                    }
                }
            }
            Rectangle { width: 1; Layout.fillHeight: true; color: theme.border }
    ScrollView {
        id: settingsScroll
        Layout.fillWidth: true
        Layout.fillHeight: true
        bottomPadding: 12
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            width: settingsScroll.availableWidth
            spacing: 20
            SettingsCard {
                visible: root.category === "general"
                title: "General"
                Label { text: assistantCoordinator.preferences.displayName; textFormat: Text.PlainText; font.pixelSize: 18; color: theme.textPrimary }
                Label { text: "Personal workspace"; color: theme.textSecondary }
            }

            ColumnLayout {
                visible: root.category === "appearance"
                Layout.fillWidth: true
                spacing: 18
                Label { text: "Appearance"; font.pixelSize: 34; font.weight: Font.DemiBold; color: theme.textPrimary }
                Label { text: "Theme"; font.pixelSize: 21; font.weight: Font.DemiBold; color: theme.textPrimary }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 14
                    Repeater {
                        model: [{key:"dark", label:"Botanical Dusk"}, {key:"light", label:"Light"}, {key:"system", label:"System"}]
                        delegate: ItemDelegate {
                            id: themeChoice
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            implicitHeight: 144
                            Accessible.name: modelData.label
                            leftPadding: 0; rightPadding: 0
                            background: Item {}
                            contentItem: ColumnLayout {
                                Rectangle {
                                    Layout.fillWidth: true; Layout.fillHeight: true
                                    clip: true; radius: 12
                                    color: themeChoice.modelData.key === "dark" ? "#251626" : "#f4ede6"
                                    Rectangle {
                                        visible: themeChoice.modelData.key === "system"
                                        x: parent.width * 0.51; y: 3
                                        width: parent.width * 0.49 - 3; height: parent.height - 6
                                        radius: 8; color: "#251626"
                                    }
                                    Rectangle {
                                        visible: root.themeMode === themeChoice.modelData.key
                                        anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 8
                                        width: 22; height: 22; radius: 11; color: theme.accent
                                        Label { anchors.centerIn: parent; text: "✓"; color: "#27121f"; font.bold: true }
                                    }
                                    border.width: 2
                                    border.color: themeChoice.activeFocus || root.themeMode === themeChoice.modelData.key ? theme.accent : theme.border
                                    Rectangle {
                                        x: 8; y: 8; width: parent.width * 0.28; height: parent.height - 16; radius: 6
                                        color: themeChoice.modelData.key === "dark" ? "#322034" : "#ded0d3"
                                    }
                                    Column {
                                        x: parent.width * 0.36; y: 23; width: parent.width * 0.52; spacing: 9
                                        Repeater {
                                            model: [0.93, 0.72, 0.84]
                                            Rectangle {
                                                required property real modelData
                                                width: parent.width * modelData; height: 7; radius: 3
                                                color: themeChoice.modelData.key === "light" ? "#cebbc6" : "#72495f"
                                            }
                                        }
                                    }
                                }
                                Label { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; text: themeChoice.modelData.label; font.pixelSize: 15; color: theme.textPrimary }
                            }
                            onClicked: root.themeRequested(modelData.key)
                        }
                    }
                }
                PreferenceRow {
                    label: "Text size"
                    editor: ComboBox { model: ["Small", "Medium", "Large"]; currentIndex: root.bodySize === 13 ? 0 : root.bodySize === 17 ? 2 : 1; onActivated: root.bodySizeRequested([13,15,17][currentIndex]) }
                }
                PreferenceRow {
                    label: "Interface density"
                    editor: ComboBox { model: ["Comfortable", "Compact"]; currentIndex: root.compact ? 1 : 0; onActivated: root.compactRequested(currentIndex === 1) }
                }
                PreferenceRow {
                    label: "Reduce motion"
                    editor: DuskSwitch { checked: root.reducedMotion; Accessible.name: "Reduce motion"; onToggled: root.reducedMotionRequested(checked) }
                }
                PreferenceRow {
                    label: "Show recent chats"
                    editor: DuskSwitch { checked: root.showRecentChats; Accessible.name: "Show recent chats"; onToggled: root.recentChatsRequested(checked) }
                }
            }

            SettingsCard {
                visible: root.category === "automations"
                title: "Watched folders"
                Label { visible: root.watched.length === 0; text: "No watched folders yet. Add a folder and ELLA will keep it current every 15 minutes."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary }
                Repeater {
                    model: root.watched
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        ColumnLayout {
                            Layout.fillWidth: true
                            Label { text: modelData.path; Layout.fillWidth: true; elide: Text.ElideMiddle; color: theme.textPrimary }
                            Label { text: modelData.lastError || (modelData.lastScanAt ? "Last checked " + String(modelData.lastScanAt).slice(0, 16) : "Waiting for first scan"); color: modelData.lastError ? theme.dangerText : theme.textMuted; font.pixelSize: 11 }
                        }
                        EllaButton { tokens: theme; text: "Remove watch"; onClicked: libraryService.removeWatchedFolder(Number(modelData.id)) }
                    }
                }
                RowLayout {
                    EllaButton { tokens: theme; text: "+ Add sources"; tone: "primary"; onClicked: root.addSources() }
                    EllaButton { tokens: theme; text: "Scan now"; enabled: !libraryService.activity.running; onClicked: libraryService.scanNow() }
                }
            }

            SettingsCard {
                visible: root.category === "storage"
                title: "Storage and ownership"
                Label { text: "Database  " + root.bytes(root.storage.databaseBytes) + "    Preview cache  " + root.bytes(root.storage.cacheBytes) + "    Notes  " + root.bytes(root.storage.notesBytes) + "    Components  " + root.bytes(root.storage.componentBytes); Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary }
                Label { text: "Private backup includes the entire library database and ELLA notes, including indexed text, conversations, memories, deleted records and protected account data. Original source files stay in place. Keep this unencrypted archive private."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary; font.pixelSize: 12 }
                Label { visible: text.length > 0; text: workspaceService.restoreWarning; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.dangerText }
                Label { visible: workspaceService.restorePending; text: "A checked backup will replace your library at restart. Cancel now to keep using the current library."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textPrimary }
                Flow {
                    Layout.fillWidth: true; spacing: 8
                    EllaButton { tokens: theme; text: "Back up library…"; tone: "primary"; enabled: !workspaceService.busy; onClicked: backupDialog.open() }
                    EllaButton { tokens: theme; text: "Restore…"; enabled: !workspaceService.busy && !workspaceService.restorePending; onClicked: restoreDialog.open() }
                    EllaButton { tokens: theme; text: "Cancel pending restore"; visible: workspaceService.restorePending; enabled: !workspaceService.busy; onClicked: root.notify(workspaceService.cancelPendingRestore() ? "Restore cancelled." : "Could not cancel restore.") }
                    EllaButton { tokens: theme; text: "Clear preview cache"; enabled: !workspaceService.busy; onClicked: workspaceService.clearDerivedCaches() }
                    EllaButton { tokens: theme; text: "Clear local history"; onClicked: root.notify(workspaceService.clearHistory() ? "Search and reading history cleared." : "Could not clear history.") }
                }
                Label { text: "Shareable export"; font.weight: Font.DemiBold; color: theme.textPrimary }
                Label { text: "Only selected content from active files is included. Chats, memories, catalog paths and note front matter stay private. Review titles, quotes and free text before sharing. Exports cannot restore a library."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary; font.pixelSize: 12 }
                Flow {
                    Layout.fillWidth: true; spacing: 8
                    CheckBox { id: exportNotes; text: "Markdown notes"; checked: true; palette.windowText: theme.textPrimary }
                    CheckBox { id: exportAnnotations; text: "Annotations and quotes"; checked: true; palette.windowText: theme.textPrimary }
                    CheckBox { id: exportDocumentNotes; text: "Document notes"; checked: true; palette.windowText: theme.textPrimary }
                }
                EllaButton { tokens: theme; text: "Export selection…"; enabled: !workspaceService.busy && (exportNotes.checked || exportAnnotations.checked || exportDocumentNotes.checked); onClicked: exportDialog.open() }
                ProgressBar { visible: workspaceService.busy; indeterminate: true; Layout.fillWidth: true }
                RowLayout {
                    visible: workspaceService.busy
                    Label { text: workspaceService.status; color: theme.textSecondary }
                    EllaButton { tokens: theme; text: "Cancel"; onClicked: workspaceService.cancelOperation() }
                }
            }

            SettingsCard {
                visible: root.category === "intelligence"
                title: "Assistant preferences"
                EllaTextField {
                    id: displayNameField
                    tokens: theme
                    Layout.fillWidth: true
                    text: assistantCoordinator.preferences.displayName
                    maximumLength: 64
                    placeholderText: "Display name"
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "Tone"; Layout.fillWidth: true }
                    ComboBox { id: toneChoice; model: ["warm","formal","direct"]; currentIndex: model.indexOf(assistantCoordinator.preferences.tone) }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "Answer length"; Layout.fillWidth: true }
                    ComboBox { id: lengthChoice; model: ["balanced","short","detailed"]; currentIndex: model.indexOf(assistantCoordinator.preferences.length) }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "Language"; Layout.fillWidth: true }
                    ComboBox { id: languageChoice; model: ["auto","en","fa"]; currentIndex: model.indexOf(assistantCoordinator.preferences.language) }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label { Layout.fillWidth: true; text: "Local context"; font.bold: true }
                }
                Repeater {
                    id: profileFields
                    model: ["experience", "units", "tools", "directories", "interests", "workflows", "languages"]
                    delegate: RowLayout {
                        required property string modelData
                        required property int index
                        property alias value: entry.text
                        Layout.fillWidth: true
                        Label { text: ["Experience","Units","Developer tools","Working directories","Interests","Frequent workflows","Other languages"][index]; Layout.preferredWidth: 150 }
                        EllaTextField { id: entry; tokens: theme; Layout.fillWidth: true; maximumLength: 120; Accessible.name: modelData; text: assistantCoordinator.preferences[modelData] }
                    }
                }
                RowLayout {
                    visible: root.assistantConfig.mode === "hybrid"
                    Layout.fillWidth: true
                    Label { text: "Hybrid routing"; Layout.fillWidth: true }
                    ComboBox { id: routeChoice; model: ["auto","local","hybrid"]; currentIndex: model.indexOf(assistantCoordinator.preferences.route) }
                }
                Label {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: "Hybrid can send eligible standalone questions and drafts for review. Library sources, memories and chat history stay local."
                }
                RowLayout {
                    EllaButton {
                        tokens: theme; text: "Save preferences"; tone: "primary"
                        onClicked: {
                            const values = {
                                displayName: displayNameField.text.trim(), tone: toneChoice.currentText,
                                length: lengthChoice.currentText, language: languageChoice.currentText,
                                route: routeChoice.currentText
                            }
                            for (let i = 0; i < profileFields.count; ++i)
                                values[profileFields.model[i]] = profileFields.itemAt(i).value.trim()
                            const ok = assistantCoordinator.savePreferences(values)
                            root.notify(ok ? "Preferences saved" : assistantCoordinator.status)
                        }
                    }
                    EllaButton {
                        tokens: theme; text: "Reset"
                        onClicked: {
                            assistantCoordinator.savePreferences({displayName:"User", tone:"warm", length:"balanced", language:"auto", route:"auto"})
                            displayNameField.text = "User"
                            for (let i = 0; i < profileFields.count; ++i) profileFields.itemAt(i).value = ""
                            toneChoice.currentIndex = 0; lengthChoice.currentIndex = 0
                            languageChoice.currentIndex = 0; routeChoice.currentIndex = 0
                        }
                    }
                    EllaButton { tokens: theme; text: "Review memory"; onClicked: root.openMemory() }
                }
            }

            SettingsCard {
                visible: root.category === "models"
                title: "Assistant provider"
                Label { text: "Choose where ELLA processes your questions. You can switch back to local processing at any time."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary }
                Label { text: "Current mode: " + String(root.assistantConfig.mode || "simulation") + (root.assistantConfig.model ? " · " + root.assistantConfig.model : "") + ((root.assistantConfig.mode === "hybrid" || root.assistantConfig.mode === "managed") && root.assistantConfig.workerDevice ? " · " + root.assistantConfig.workerDevice : ""); Layout.fillWidth: true; elide: Text.ElideRight; color: theme.textPrimary; font.bold: true }
                TabBar { id: assistantMode; Layout.fillWidth: true
                    currentIndex: root.assistantConfig.mode === "cloud" ? 1 : (root.assistantConfig.mode === "local" ? 0 : 2)
                    ProviderTab { text: "Local model" }
                    ProviderTab { text: "Cloud" }
                    ProviderTab { text: "Qwen + Astra" }
                }
                StackLayout { Layout.fillWidth: true; currentIndex: assistantMode.currentIndex
                    ColumnLayout { spacing: 10
                        Label { text: "Connect to an OpenAI-compatible server running on this computer. ELLA sends only bounded retrieved excerpts and approved memories."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary; font.pixelSize: 12 }
                        EllaTextField { id: localAssistantUrl; tokens: theme; Layout.fillWidth: true; text: root.assistantConfig.mode === "local" ? String(root.assistantConfig.baseUrl || "") : "http://127.0.0.1:8080/v1"; placeholderText: "Loopback base URL" }
                        EllaTextField { id: localAssistantModel; tokens: theme; Layout.fillWidth: true; text: root.assistantConfig.mode === "local" ? String(root.assistantConfig.model || "") : "Qwen3.5-9B-Q4_K_M"; placeholderText: "Exact model identity" }
                        EllaButton { tokens: theme; text: "Save local provider"; tone: "primary"; onClicked: root.notify(assistantService.configureLocal(localAssistantUrl.text, localAssistantModel.text) ? "Local assistant provider saved." : assistantService.statusMessage) }
                    }
                    ColumnLayout { spacing: 10
                        Label { text: "Cloud accepts only eligible standalone questions. History, documents, memories and custom styles require a local provider. Entering a new key replaces the protected credential already stored on this Windows account."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary; font.pixelSize: 12 }
                        EllaTextField { id: cloudAssistantModel; tokens: theme; Layout.fillWidth: true; text: root.assistantConfig.mode === "cloud" ? String(root.assistantConfig.model || "") : ""; placeholderText: "Cloud model identity" }
                        EllaTextField { id: cloudAssistantKey; tokens: theme; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: root.assistantConfig.cloudCredentialStored ? "Protected credential stored — enter to replace" : "API key" }
                        EllaButton {
                            tokens: theme; visible: !!root.assistantConfig.cloudCredentialStored
                            text: "Remove cloud credential"; enabled: !assistantService.active
                            onClicked: {
                                cloudAssistantKey.clear()
                                root.notify(assistantService.removeCloudCredential() ? "Cloud credential removed." : assistantService.statusMessage)
                            }
                        }
                        EllaButton { tokens: theme; text: root.assistantConfig.cloudCredentialStored ? "Replace cloud credential" : "Save cloud provider"; tone: "primary"; onClicked: { const ok = assistantService.configureCloud(cloudAssistantModel.text, cloudAssistantKey.text); if (ok) cloudAssistantKey.clear(); root.notify(ok ? "Cloud assistant provider saved." : assistantService.statusMessage) } }
                    }
                    ColumnLayout {
                        spacing: 10
                        Label {
                            Layout.fillWidth: true
                            text: "Qwen runs on this PC. Hybrid uses your Codex ChatGPT sign-in for GPT-6.3 Astra to plan and review. Questions and local drafts go to Astra. Drafts may summarize private information. Source documents and memory records stay on this PC."
                            wrapMode: Text.WordWrap
                            color: theme.textSecondary
                        }
                        EllaButton {
                            tokens: theme
                            text: "Use Hybrid and share questions and drafts"
                            tone: "primary"
                            enabled: !assistantService.active
                            onClicked: root.notify(assistantService.configureManaged(true) ? "Hybrid enabled." : assistantService.statusMessage)
                        }
                        EllaButton {
                            tokens: theme
                            text: "Use Qwen locally only"
                            enabled: !assistantService.active
                            onClicked: root.notify(assistantService.configureManaged(false) ? "Local Qwen enabled." : assistantService.statusMessage)
                        }
                    }
                }
                Flow { Layout.fillWidth: true; spacing: 8
                    EllaButton { tokens: theme; text: "Reconnect configured provider"; enabled: !assistantService.simulationMode; onClicked: assistantService.reconnect() }
                    EllaButton { tokens: theme; text: "Disable inference"; onClicked: { assistantService.useSimulation(); root.notify("Assistant inference disabled.") } }
                }
                Label { text: assistantService.connectionState + " · " + assistantService.statusMessage; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: assistantService.available && !assistantService.simulationMode ? theme.accent : theme.textMuted; font.pixelSize: 11 }
            }

            SettingsCard {
                visible: root.category === "integrations"
                title: "Optional capabilities"
                Label { text: "The core app remains useful without downloads. Install components only when you need OCR, transcription, faithful Office rendering, media playback, or meaning-based search."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary }
                Repeater {
                    model: componentManager.components
                    delegate: Rectangle {
                        required property var modelData
                        Layout.fillWidth: true; implicitHeight: componentRow.implicitHeight + 22; radius: 10; color: theme.panelSoft; border.color: theme.border
                        RowLayout {
                            id: componentRow; anchors.fill: parent; anchors.margins: 11; spacing: 12
                            ColumnLayout {
                                Layout.fillWidth: true
                                Label { text: modelData.name; font.bold: true; color: theme.textPrimary }
                                Label { text: modelData.description; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary; font.pixelSize: 11 }
                                Label { text: modelData.installed ? "Installed · " + root.bytes(modelData.installedBytes) : (modelData.available ? "Download · " + root.bytes(modelData.downloadBytes) : "No audited download published — choose a compatible local tool"); Layout.fillWidth: true; wrapMode: Text.WordWrap; color: modelData.installed || modelData.configured ? theme.accent : theme.textMuted; font.pixelSize: 10 }
                            }
                            ColumnLayout {
                                EllaButton { tokens: theme; text: modelData.installed ? "Remove" : "Install"; enabled: !componentManager.busy && (modelData.installed || modelData.available); onClicked: modelData.installed ? componentManager.remove(modelData.id) : componentManager.install(modelData.id) }
                                EllaButton { tokens: theme; text: "Choose local…"; enabled: !componentManager.busy && !modelData.installed; onClicked: { localComponentDialog.componentId = modelData.id; localComponentDialog.open() } }
                            }
                        }
                    }
                }
                ProgressBar { visible: componentManager.busy; from: 0; to: 1; value: componentManager.progress; Layout.fillWidth: true }
                RowLayout {
                    EllaButton { tokens: theme; text: "Load audited catalogue…"; enabled: !componentManager.busy; onClicked: manifestDialog.open() }
                    EllaButton { tokens: theme; text: "Rebuild meaning index"; visible: semanticSearchService.available; enabled: !semanticSearchService.busy; onClicked: semanticSearchService.rebuildIndex() }
                    EllaButton { tokens: theme; text: "Cancel installation"; visible: componentManager.busy; onClicked: componentManager.cancel() }
                }
                Label { visible: semanticSearchService.available; text: semanticSearchService.status; color: theme.textSecondary; font.pixelSize: 11 }
            }

            SettingsCard {
                visible: root.category === "about"
                title: "About and updates"
                Label { text: "ELLA " + String(fileListModel.releaseMetadata().version || "1.0") + " · " + String(fileListModel.releaseMetadata().channel || "preview"); color: theme.textPrimary }
                Label { text: "Open source under Apache-2.0. Update checks are manual and open the verified GitHub Releases page."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary }
                EllaButton { tokens: theme; text: "Check releases…"; onClicked: workspaceService.openReleasePage() }
            }
            SettingsCard {
                visible: root.category === "advanced"
                title: "Local execution engine"
                Label { text: "Simulation remains the default. Real mode connects only to one existing LocalForge project through its current-user authenticated pipe."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary }
                Label { text: "Mode: " + (executionService.simulationMode ? "simulation" : "real") + " · Endpoint: " + executionService.connectionState + " · Conductor: " + executionService.conductorState; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textPrimary }
                RowLayout { Layout.fillWidth: true
                    EllaTextField { id: stateRootField; tokens: theme; Layout.fillWidth: true; text: String(root.engineConfig.stateRoot || ""); placeholderText: "Existing state root" }
                    EllaButton { tokens: theme; text: "Choose…"; onClicked: stateRootDialog.open() }
                }
                RowLayout { Layout.fillWidth: true
                    EllaTextField { id: assetsRootField; tokens: theme; Layout.fillWidth: true; text: String(root.engineConfig.assetsRoot || ""); placeholderText: "Existing assets root" }
                    EllaButton { tokens: theme; text: "Choose…"; onClicked: assetsRootDialog.open() }
                }
                Label { text: "Selected project: " + (root.engineConfig.projectId || "none"); Layout.fillWidth: true; elide: Text.ElideMiddle; color: theme.textSecondary }
                RowLayout { Layout.fillWidth: true
                    ComboBox { id: projectPicker; Layout.fillWidth: true; model: executionService.projects; textRole: "label"; valueRole: "id"; enabled: count > 0 }
                    EllaButton { tokens: theme; text: "Discover"; enabled: !executionService.simulationMode && executionService.available; onClicked: executionService.discoverProjects() }
                    EllaButton { tokens: theme; text: "Select"; enabled: projectPicker.count > 0; onClicked: root.notify(executionService.selectProject(String(projectPicker.currentValue)) ? "LocalForge project selected." : executionService.statusMessage) }
                }
                RowLayout { Layout.fillWidth: true
                    EllaTextField { id: engineConfigField; tokens: theme; Layout.fillWidth: true; text: String(root.engineConfig.configFile || ""); placeholderText: "Optional LocalForge TOML file" }
                    EllaButton { tokens: theme; text: "Choose…"; onClicked: engineConfigDialog.open() }
                }
                Flow { Layout.fillWidth: true; spacing: 8
                    EllaButton { tokens: theme; text: "Save and connect"; tone: "primary"; onClicked: root.notify(executionService.configureReal(stateRootField.text, assetsRootField.text, "", engineConfigField.text) ? "LocalForge configuration saved. Start or connect to the conductor, then discover projects." : executionService.statusMessage) }
                    EllaButton { tokens: theme; text: "Start configured conductor"; enabled: !executionService.simulationMode && executionService.conductorState !== "starting"; onClicked: root.notify(executionService.startConductor() ? "Starting the configured conductor." : "The conductor could not be started.") }
                    EllaButton { tokens: theme; text: "Stop ELLA-owned conductor"; visible: executionService.conductorOwned; onClicked: executionService.stopOwnedConductor() }
                    EllaButton { tokens: theme; text: "Reconnect"; enabled: !executionService.simulationMode; onClicked: executionService.reconnect() }
                    EllaButton { tokens: theme; text: "Use simulation"; onClicked: { executionService.useSimulation(); root.notify("Simulation mode enabled.") } }
                }
                Label { text: "ELLA launches only the fixed LocalForge conductor module with these validated paths. It never accepts a shell command, creates a project, or changes a plan from this screen."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textMuted; font.pixelSize: 11 }
            }
            Item { Layout.preferredHeight: 20 }
        }
    }

        }
    }

    component DuskSwitch: Switch {
        id: toggle
        indicator: Rectangle {
            x: toggle.leftPadding
            y: (toggle.height - height) / 2
            implicitWidth: 52; implicitHeight: 28
            radius: 14
            color: toggle.checked ? theme.accent : theme.panelMuted
            border.color: toggle.activeFocus ? theme.textPrimary : "transparent"
            Rectangle {
                x: toggle.checked ? parent.width - width - 4 : 4
                anchors.verticalCenter: parent.verticalCenter
                width: 20; height: 20; radius: 10
                color: "#fff5e8"
            }
        }
    }

    component PreferenceRow: ColumnLayout {
        id: preference
        required property string label
        property Item editor
        onEditorChanged: if (editor) editor.parent = preferenceBody
        Layout.fillWidth: true
        spacing: 8
        Rectangle { Layout.fillWidth: true; height: 1; color: theme.border }
        RowLayout {
            id: preferenceBody
            Layout.fillWidth: true
            Label { Layout.fillWidth: true; text: preference.label; color: theme.textPrimary; font.pixelSize: 17 }
        }
    }

    component ProviderTab: TabButton {
        id: providerTab
        hoverEnabled: true
        implicitHeight: 40
        background: Rectangle {
            radius: 9
            color: providerTab.checked ? theme.accentSoft : providerTab.hovered ? theme.panelMuted : theme.panelSoft
            border.color: providerTab.activeFocus ? theme.accent : theme.border
        }
        contentItem: Label {
            text: providerTab.text
            color: providerTab.checked ? theme.accent : theme.textPrimary
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }

    component SettingsCard: Rectangle {
        id: card
        default property alias contents: body.data
        property string title: ""
        Layout.fillWidth: true
        implicitHeight: body.implicitHeight + 34
        radius: 14; color: theme.panel; border.color: theme.border
        ColumnLayout {
            id: body; anchors.fill: parent; anchors.margins: 17; spacing: 12
            Label { text: card.title; font.pixelSize: 18; font.bold: true; color: theme.textPrimary; Layout.fillWidth: true }
        }
    }
}
