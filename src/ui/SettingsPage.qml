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
    signal darkModeRequested(bool value)
    signal reducedMotionRequested(bool value)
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
        title: "Save ELLA library backup"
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
        title: "Export notes and annotations"
        fileMode: FileDialog.SaveFile
        nameFilters: ["ELLA knowledge export (*.ella-export)"]
        defaultSuffix: "ella-export"
        onAccepted: workspaceService.exportKnowledge(selectedFile)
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

    ScrollView {
        anchors.fill: parent
        contentWidth: availableWidth
        ColumnLayout {
            width: parent.width
            spacing: 20
            anchors.margins: 28
            Item { Layout.preferredHeight: 8 }
            Label { text: "Settings"; font.pixelSize: 30; font.bold: true; color: theme.textPrimary }
            Label { text: "Your library stays local. Choose what ELLA stores and which optional tools it may use."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary }

            SettingsCard {
                title: "Appearance"
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "Dark theme"; Layout.fillWidth: true; color: theme.textPrimary }
                    Switch { checked: root.darkMode; Accessible.name: "Dark theme"; onToggled: root.darkModeRequested(checked) }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "Reduce animation"; Layout.fillWidth: true; color: theme.textPrimary }
                    Switch { checked: root.reducedMotion; Accessible.name: "Reduce animation"; onToggled: root.reducedMotionRequested(checked) }
                }
            }

            SettingsCard {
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
                title: "Storage and ownership"
                Label { text: "Database  " + root.bytes(root.storage.databaseBytes) + "    Preview cache  " + root.bytes(root.storage.cacheBytes) + "    Notes  " + root.bytes(root.storage.notesBytes) + "    Components  " + root.bytes(root.storage.componentBytes); Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary }
                Label { text: "Backups include catalog metadata, notes, annotations, tags, saved searches, and watched-folder settings. Original source files are never copied."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary; font.pixelSize: 12 }
                Flow {
                    Layout.fillWidth: true; spacing: 8
                    EllaButton { tokens: theme; text: "Back up library…"; tone: "primary"; enabled: !workspaceService.busy; onClicked: backupDialog.open() }
                    EllaButton { tokens: theme; text: "Restore…"; enabled: !workspaceService.busy; onClicked: restoreDialog.open() }
                    EllaButton { tokens: theme; text: "Export knowledge…"; enabled: !workspaceService.busy; onClicked: exportDialog.open() }
                    EllaButton { tokens: theme; text: "Clear preview cache"; enabled: !workspaceService.busy; onClicked: workspaceService.clearDerivedCaches() }
                    EllaButton { tokens: theme; text: "Clear local history"; onClicked: root.notify(workspaceService.clearHistory() ? "Search and reading history cleared." : "Could not clear history.") }
                }
                ProgressBar { visible: workspaceService.busy; indeterminate: true; Layout.fillWidth: true }
                Label { visible: workspaceService.busy; text: workspaceService.status; color: theme.textSecondary }
            }

            SettingsCard {
                title: "Assistant provider"
                Label { text: "Inference is off until you explicitly choose a provider. Local endpoints must be loopback-only; cloud uses the fixed Responses destination and stores the key with Windows credential protection."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary }
                Label { text: "Current mode: " + String(root.assistantConfig.mode || "simulation") + (root.assistantConfig.model ? " · " + root.assistantConfig.model : ""); Layout.fillWidth: true; elide: Text.ElideRight; color: theme.textPrimary; font.bold: true }
                TabBar { id: assistantMode; Layout.fillWidth: true
                    TabButton { text: "Local model" }
                    TabButton { text: "Cloud" }
                }
                StackLayout { Layout.fillWidth: true; currentIndex: assistantMode.currentIndex
                    ColumnLayout { spacing: 10
                        Label { text: "Connect to an OpenAI-compatible server running on this computer. ELLA sends only bounded retrieved excerpts and approved memories."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary; font.pixelSize: 12 }
                        EllaTextField { id: localAssistantUrl; tokens: theme; Layout.fillWidth: true; text: root.assistantConfig.mode === "local" ? String(root.assistantConfig.baseUrl || "") : "http://127.0.0.1:8080/v1"; placeholderText: "Loopback base URL" }
                        EllaTextField { id: localAssistantModel; tokens: theme; Layout.fillWidth: true; text: root.assistantConfig.mode === "local" ? String(root.assistantConfig.model || "") : "Qwen3.5-9B-Q4_K_M"; placeholderText: "Exact model identity" }
                        EllaButton { tokens: theme; text: "Save local provider"; tone: "primary"; onClicked: root.notify(assistantService.configureLocal(localAssistantUrl.text, localAssistantModel.text) ? "Local assistant provider saved." : assistantService.statusMessage) }
                    }
                    ColumnLayout { spacing: 10
                        Label { text: "Cloud is optional and never selected as a fallback. Entering a new key replaces the protected credential already stored on this Windows account."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary; font.pixelSize: 12 }
                        EllaTextField { id: cloudAssistantModel; tokens: theme; Layout.fillWidth: true; text: root.assistantConfig.mode === "cloud" ? String(root.assistantConfig.model || "") : ""; placeholderText: "Cloud model identity" }
                        EllaTextField { id: cloudAssistantKey; tokens: theme; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: root.assistantConfig.cloudCredentialStored ? "Protected credential stored — enter to replace" : "API key" }
                        EllaButton { tokens: theme; text: root.assistantConfig.cloudCredentialStored ? "Replace cloud credential" : "Save cloud provider"; tone: "primary"; onClicked: { const ok = assistantService.configureCloud(cloudAssistantModel.text, cloudAssistantKey.text); if (ok) cloudAssistantKey.clear(); root.notify(ok ? "Cloud assistant provider saved." : assistantService.statusMessage) } }
                    }
                }
                Flow { Layout.fillWidth: true; spacing: 8
                    EllaButton { tokens: theme; text: "Reconnect configured provider"; enabled: !assistantService.simulationMode; onClicked: assistantService.reconnect() }
                    EllaButton { tokens: theme; text: "Disable inference"; onClicked: { assistantService.useSimulation(); root.notify("Assistant inference disabled.") } }
                }
                Label { text: assistantService.connectionState + " · " + assistantService.statusMessage; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: assistantService.available && !assistantService.simulationMode ? theme.accent : theme.textMuted; font.pixelSize: 11 }
            }

            SettingsCard {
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
                title: "About and updates"
                Label { text: "ELLA " + String(fileListModel.releaseMetadata().version || "1.0") + " · " + String(fileListModel.releaseMetadata().channel || "preview"); color: theme.textPrimary }
                Label { text: "Open source under Apache-2.0. Update checks are manual and open the verified GitHub Releases page."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary }
                EllaButton { tokens: theme; text: "Check releases…"; onClicked: workspaceService.openReleasePage() }
            }
            SettingsCard {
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
