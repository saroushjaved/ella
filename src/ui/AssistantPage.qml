import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    required property bool darkMode
    signal openSource(int fileId, var anchor)
    signal openSettings()
    signal executionDraftRequested(var draft)
    property string suggestionMessageId: ""
    EllaTokens { id: theme; darkMode: root.darkMode }

    function citationAnchor(citation) {
        try { return JSON.parse(citation.locatorJson || "{}") } catch (error) { return ({}) }
    }
    function submit() {
        const question = composer.text.trim()
        if (!question) return
        if (assistantCoordinator.submit(question, intentPicker.currentValue)) composer.clear()
    }
    function proposeMemory(messageId) { suggestionMessageId = messageId; suggestionText.clear(); suggestionRationale.clear(); suggestionDialog.open(); suggestionText.forceActiveFocus() }

    RowLayout {
        anchors.fill: parent; anchors.margins: 24; spacing: 18
        EllaPanel {
            tokens: theme; Layout.preferredWidth: 270; Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 16; spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "Conversations"; color: theme.textPrimary; font.pixelSize: 16; font.bold: true; Layout.fillWidth: true }
                    EllaButton { tokens: theme; text: "+ New"; Accessible.description: "Start a new assistant conversation"; enabled: !assistantCoordinator.active; onClicked: assistantCoordinator.newConversation() }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: theme.border }
                ScrollView {
                    Layout.fillWidth: true; Layout.fillHeight: true; contentWidth: availableWidth
                    ColumnLayout {
                        width: parent.width; spacing: 6
                        Repeater {
                            model: assistantCoordinator.conversations
                            delegate: ItemDelegate {
                                required property var modelData
                                Layout.fillWidth: true; implicitHeight: 54
                                Accessible.name: "Open conversation " + (modelData.title || "Untitled")
                                background: Rectangle { radius: 9; color: assistantCoordinator.currentConversationId === modelData.id ? theme.accentSoft : (parent.hovered ? theme.panelMuted : "transparent"); border.color: parent.activeFocus ? theme.accent : "transparent" }
                                contentItem: Column {
                                    spacing: 3
                                    Label { width: parent.width; text: modelData.title || "Untitled conversation"; color: theme.textPrimary; elide: Text.ElideRight; font.bold: assistantCoordinator.currentConversationId === modelData.id }
                                    Label { width: parent.width; text: modelData.providerMode + " · " + modelData.status; color: theme.textMuted; font.pixelSize: 11; elide: Text.ElideRight }
                                }
                                onClicked: assistantCoordinator.openConversation(modelData.id)
                            }
                        }
                        Repeater {
                            model: assistantCoordinator.executionDrafts
                            delegate: Rectangle { required property var modelData; Layout.fillWidth: true; implicitHeight: draftColumn.implicitHeight + 24; radius: 12; color: theme.warningBg; border.color: theme.warningBorder
                                ColumnLayout { id: draftColumn; anchors.fill: parent; anchors.margins: 12; spacing: 8
                                    RowLayout { Layout.fillWidth: true
                                        Label { text: "Execution draft"; color: theme.warningText; font.bold: true; Layout.fillWidth: true }
                                        Label { text: modelData.status; color: theme.warningText; font.pixelSize: 11 }
                                    }
                                    Label { Layout.fillWidth: true; text: modelData.objective; color: theme.textPrimary; wrapMode: Text.WordWrap }
                                    Label { Layout.fillWidth: true; text: "Draft only — opening the Execution lab does not authorize or start a run."; color: theme.warningText; font.pixelSize: 11; wrapMode: Text.WordWrap }
                                    EllaButton { visible: modelData.status === "draft"; tokens: theme; text: "Review in Execution lab"; onClicked: { const draft=assistantCoordinator.handoffExecutionDraft(modelData.id); if (draft.id) root.executionDraftRequested(draft) } }
                                }
                            }
                        }
                        Label { visible: assistantCoordinator.conversations.length === 0; Layout.fillWidth: true; text: "Your grounded conversations will appear here."; color: theme.textMuted; wrapMode: Text.WordWrap; topPadding: 12 }
                    }
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 0; spacing: 14
            RowLayout {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                ColumnLayout {
                    Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 2
                    Label { text: "Assistant"; color: theme.textPrimary; font.pixelSize: 30; font.bold: true }
                    Label { Layout.fillWidth: true; Layout.minimumWidth: 0; text: "Answers grounded in passages from your indexed library."; color: theme.textSecondary; font.pixelSize: 13; elide: Text.ElideRight }
                }
                EllaButton { tokens: theme; text: "Activity"; Accessible.description: "Review redacted assistant activity"; onClicked: activityDialog.open() }
                EllaButton { tokens: theme; text: "Memory"; Accessible.description: "Review assistant memory"; onClicked: memoryDialog.open() }
                Rectangle { Layout.maximumWidth: 240; Layout.preferredWidth: Math.min(240, providerLabel.implicitWidth + 22); radius: 12; color: assistantService.available && !assistantService.simulationMode ? theme.accentSoft : theme.warningBg; border.color: assistantService.available && !assistantService.simulationMode ? theme.accentBorder : theme.warningBorder; implicitHeight: 32
                    Label { id: providerLabel; anchors.fill: parent; anchors.margins: 8; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; text: assistantService.simulationMode ? "Provider setup needed" : (assistantService.configuration.mode + " · " + assistantService.configuration.model); color: assistantService.available && !assistantService.simulationMode ? theme.accent : theme.warningText; font.pixelSize: 12; font.bold: true }
                }
            }

            EllaPanel {
                visible: assistantService.simulationMode || !assistantService.available
                tokens: theme; fillColor: theme.warningBg; borderLine: theme.warningBorder; Layout.fillWidth: true; implicitHeight: setupRow.implicitHeight + 28
                RowLayout {
                    id: setupRow; anchors.fill: parent; anchors.margins: 14; spacing: 14
                    Label { Layout.fillWidth: true; Layout.minimumWidth: 0; text: assistantService.simulationMode ? "Choose a loopback local model or explicitly configure cloud inference before sending questions." : assistantService.statusMessage; color: theme.warningText; wrapMode: Text.WordWrap }
                    EllaButton { tokens: theme; text: "Open settings"; onClicked: root.openSettings() }
                }
            }

            EllaPanel {
                tokens: theme; Layout.fillWidth: true; Layout.fillHeight: true
                ScrollView {
                    id: transcript; anchors.fill: parent; anchors.margins: 16; contentWidth: availableWidth
                    ColumnLayout {
                        width: parent.width; spacing: 14
                        Item { visible: assistantCoordinator.messages.length === 0; Layout.fillWidth: true; Layout.preferredHeight: Math.max(220, transcript.availableHeight - 20)
                            ColumnLayout { anchors.centerIn: parent; width: Math.min(500, parent.width - 40); spacing: 12
                                Label { Layout.alignment: Qt.AlignHCenter; text: "Ask from what you already know"; color: theme.textPrimary; font.pixelSize: 24; font.bold: true }
                                Label { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; text: "ELLA retrieves relevant indexed passages first. Answers can cite only those passages, and citations are rechecked before they are saved."; color: theme.textSecondary; wrapMode: Text.WordWrap; lineHeight: 1.25 }
                            }
                        }
                        Repeater {
                            model: assistantCoordinator.messages
                            delegate: Rectangle {
                                required property var modelData
                                Layout.fillWidth: true; implicitHeight: messageColumn.implicitHeight + 24; radius: 12
                                color: modelData.role === "user" ? theme.accentSoft : theme.panelSoft
                                border.color: modelData.role === "user" ? theme.accentBorder : theme.border
                                ColumnLayout {
                                    id: messageColumn; anchors.fill: parent; anchors.margins: 12; spacing: 9
                                    RowLayout { Layout.fillWidth: true
                                        Label { text: modelData.role === "user" ? "You" : "ELLA"; color: theme.textPrimary; font.bold: true; Layout.fillWidth: true }
                                        Label { text: modelData.status; color: modelData.status === "failed" ? theme.dangerText : theme.textMuted; font.pixelSize: 11 }
                                    }
                                    Label { Layout.fillWidth: true; text: modelData.content || (modelData.status === "pending" ? "Waiting for the configured provider…" : ""); color: theme.textPrimary; wrapMode: Text.WordWrap; textFormat: Text.PlainText; lineHeight: 1.2 }
                                    Flow {
                                        Layout.fillWidth: true; spacing: 8; visible: modelData.citations && modelData.citations.length > 0
                                        Repeater {
                                            model: modelData.citations || []
                                            delegate: EllaButton { required property var modelData; tokens: theme; text: "Source " + (modelData.ordinal + 1) + " · " + modelData.title; Accessible.description: "Open cited source"; onClicked: root.openSource(Number(modelData.fileId), root.citationAnchor(modelData)) }
                                        }
                                    }
                                    EllaButton { visible: modelData.role === "assistant" && modelData.status === "completed"; tokens: theme; text: "Suggest memory…"; Accessible.description: "Write a reviewable memory suggestion from this answer"; onClicked: root.proposeMemory(modelData.id) }
                                    Label { visible: modelData.errorCode; text: "Reason: " + modelData.errorCode; color: theme.dangerText; font.pixelSize: 11 }
                                }
                            }
                        }
                        Rectangle {
                            visible: assistantCoordinator.active; Layout.fillWidth: true; implicitHeight: liveColumn.implicitHeight + 24; radius: 12; color: theme.panelSoft; border.color: theme.accentBorder
                            ColumnLayout { id: liveColumn; anchors.fill: parent; anchors.margins: 12
                                Label { text: "ELLA · answering"; color: theme.accent; font.bold: true }
                                Label { Layout.fillWidth: true; text: assistantService.answerText || "Retrieving a grounded answer…"; color: theme.textPrimary; wrapMode: Text.WordWrap; textFormat: Text.PlainText }
                            }
                        }
                    }
                }
            }

            Label { visible: assistantCoordinator.status !== ""; Layout.fillWidth: true; text: assistantCoordinator.status; color: assistantCoordinator.status.indexOf("Could not") >= 0 || assistantCoordinator.status.indexOf("failed") >= 0 ? theme.dangerText : theme.textSecondary; wrapMode: Text.WordWrap; Accessible.role: Accessible.StaticText }
            EllaPanel {
                tokens: theme; Layout.fillWidth: true; implicitHeight: composerColumn.implicitHeight + 24
                ColumnLayout {
                    id: composerColumn; anchors.fill: parent; anchors.margins: 12; spacing: 10
                    TextArea { id: composer; Layout.fillWidth: true; implicitHeight: 76; enabled: !assistantCoordinator.active && (intentPicker.currentValue === "execution" || (assistantService.available && !assistantService.simulationMode)); placeholderText: intentPicker.currentValue === "execution" ? "Describe the objective to prepare for separate execution review…" : "Ask a question about your indexed sources…"; wrapMode: TextEdit.Wrap; color: theme.textPrimary; placeholderTextColor: theme.textMuted; Accessible.name: intentPicker.currentValue === "execution" ? "Execution draft objective" : "Assistant question"; background: Rectangle { radius: 9; color: theme.panelMuted; border.color: composer.activeFocus ? theme.accent : theme.border; border.width: composer.activeFocus ? 2 : 1 } Keys.onPressed: function(event) { if ((event.modifiers & Qt.ControlModifier) && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) { root.submit(); event.accepted = true } } }
                    RowLayout { Layout.fillWidth: true; Layout.minimumWidth: 0
                        ComboBox { id: intentPicker; textRole: "label"; valueRole: "value"; model: [{label:"Ask library",value:"assistant"},{label:"Prepare execution draft",value:"execution"}]; Accessible.name: "Assistant intent" }
                        Label { Layout.fillWidth: true; Layout.minimumWidth: 0; text: intentPicker.currentValue === "execution" ? "Creates a draft only; separate confirmation remains required" : "Ctrl+Enter to send · answers require indexed evidence"; color: theme.textMuted; font.pixelSize: 11; elide: Text.ElideRight }
                        EllaButton { tokens: theme; text: "Cancel"; visible: assistantCoordinator.active; tone: "danger"; onClicked: assistantCoordinator.cancel() }
                        EllaButton { tokens: theme; text: intentPicker.currentValue === "execution" ? "Save draft" : "Ask ELLA"; tone: "primary"; enabled: composer.text.trim().length > 0 && !assistantCoordinator.active && (intentPicker.currentValue === "execution" || (assistantService.available && !assistantService.simulationMode)); onClicked: root.submit() }
                    }
                }
            }
        }
    }

    Dialog {
        id: activityDialog; modal: true; anchors.centerIn: Overlay.overlay; width: Math.min(680, root.width - 80); height: Math.min(620, root.height - 80); title: "Assistant activity"; standardButtons: Dialog.Close
        background: Rectangle { radius: 16; color: theme.panel; border.color: theme.border }
        contentItem: ScrollView { contentWidth: availableWidth
            ColumnLayout { width: parent.width; spacing: 8
                Label { Layout.fillWidth: true; text: "This history contains state and safe identifiers only. Questions, excerpts, memories, credentials, and answer text are excluded."; color: theme.textSecondary; wrapMode: Text.WordWrap }
                Label { visible: assistantCoordinator.activity.length === 0; text: "No assistant activity yet."; color: theme.textMuted }
                Repeater { model: assistantCoordinator.activity
                    delegate: Rectangle { required property var modelData; Layout.fillWidth: true; implicitHeight: activityRow.implicitHeight + 20; radius: 9; color: theme.panelSoft; border.color: theme.border
                        RowLayout { id: activityRow; anchors.fill: parent; anchors.margins: 10; spacing: 12
                            Label { text: modelData.kind.replace(/_/g," "); color: theme.textPrimary; font.bold: true; Layout.fillWidth: true }
                            Label { text: String(modelData.createdAt).replace("T"," ").slice(0,19); color: theme.textMuted; font.pixelSize: 11 }
                        }
                    }
                }
            }
        }
    }
    Dialog {
        id: suggestionDialog; modal: true; anchors.centerIn: Overlay.overlay; width: Math.min(560, root.width - 80); title: "Suggest a memory"
        standardButtons: Dialog.NoButton
        background: Rectangle { radius: 16; color: theme.panel; border.color: theme.border }
        contentItem: ColumnLayout {
            spacing: 12
            Label { Layout.fillWidth: true; text: "Write what ELLA should remember. Nothing is stored as approved memory until you review and approve it."; color: theme.textSecondary; wrapMode: Text.WordWrap }
            ComboBox { id: suggestionCategory; Layout.fillWidth: true; model: ["preference", "profile", "context"]; Accessible.name: "Memory category" }
            TextArea { id: suggestionText; Layout.fillWidth: true; implicitHeight: 100; placeholderText: "Memory text (required)"; color: theme.textPrimary; wrapMode: TextEdit.Wrap; Accessible.name: "Proposed memory"; background: Rectangle { color: theme.panelMuted; radius: 8; border.color: suggestionText.activeFocus ? theme.accent : theme.border } }
            EllaTextField { id: suggestionRationale; tokens: theme; Layout.fillWidth: true; placeholderText: "Why this may be useful (optional)" }
            RowLayout { Layout.alignment: Qt.AlignRight
                EllaButton { tokens: theme; text: "Cancel"; onClicked: suggestionDialog.close() }
                EllaButton { tokens: theme; text: "Save for review"; tone: "primary"; enabled: suggestionText.text.trim().length > 0; onClicked: { if (assistantCoordinator.suggestMemory(root.suggestionMessageId, suggestionText.text, suggestionCategory.currentText, suggestionRationale.text)) suggestionDialog.close() } }
            }
        }
    }
    Dialog {
        id: memoryDialog; modal: true; anchors.centerIn: Overlay.overlay; width: Math.min(760, root.width - 80); height: Math.min(680, root.height - 80); title: "Assistant memory"; standardButtons: Dialog.Close
        background: Rectangle { radius: 16; color: theme.panel; border.color: theme.border }
        contentItem: ScrollView { contentWidth: availableWidth
            ColumnLayout { width: parent.width; spacing: 14
                Label { text: "Pending suggestions"; color: theme.textPrimary; font.pixelSize: 18; font.bold: true }
                Label { visible: assistantCoordinator.memorySuggestions.filter(function(item) { return item.status === "pending" }).length === 0; text: "No suggestions are waiting for review."; color: theme.textMuted }
                Repeater { model: assistantCoordinator.memorySuggestions
                    delegate: Rectangle { required property var modelData; visible: modelData.status === "pending"; Layout.fillWidth: true; implicitHeight: visible ? suggestionReview.implicitHeight + 22 : 0; radius: 10; color: theme.panelSoft; border.color: theme.border
                        ColumnLayout { id: suggestionReview; anchors.fill: parent; anchors.margins: 11; spacing: 8
                            Label { Layout.fillWidth: true; text: modelData.text; color: theme.textPrimary; wrapMode: Text.WordWrap }
                            Label { Layout.fillWidth: true; text: modelData.category + (modelData.rationale ? " · " + modelData.rationale : ""); color: theme.textMuted; font.pixelSize: 11; wrapMode: Text.WordWrap }
                            RowLayout { Layout.alignment: Qt.AlignRight
                                EllaButton { tokens: theme; text: "Reject"; tone: "danger"; onClicked: assistantCoordinator.reviewMemorySuggestion(modelData.id, false) }
                                EllaButton { tokens: theme; text: "Approve"; tone: "success"; onClicked: assistantCoordinator.reviewMemorySuggestion(modelData.id, true) }
                            }
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: theme.border }
                Label { text: "Approved memories"; color: theme.textPrimary; font.pixelSize: 18; font.bold: true }
                Label { visible: assistantCoordinator.memories.length === 0; text: "No approved memories. Only approved active memories are included in future questions."; color: theme.textMuted; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                Repeater { model: assistantCoordinator.memories
                    delegate: Rectangle { required property var modelData; Layout.fillWidth: true; implicitHeight: memoryEdit.implicitHeight + 22; radius: 10; color: theme.panelSoft; border.color: theme.border
                        ColumnLayout { id: memoryEdit; anchors.fill: parent; anchors.margins: 11; spacing: 8
                            EllaTextField { id: memoryText; tokens: theme; Layout.fillWidth: true; text: modelData.text; placeholderText: "Memory text" }
                            RowLayout { Layout.fillWidth: true
                                ComboBox { id: memoryCategory; model: ["preference", "profile", "context"]; Component.onCompleted: currentIndex = Math.max(0, model.indexOf(modelData.category)) }
                                Item { Layout.fillWidth: true }
                                EllaButton { tokens: theme; text: "Delete"; tone: "danger"; onClicked: assistantCoordinator.deleteMemory(modelData.id) }
                                EllaButton { tokens: theme; text: "Save"; onClicked: assistantCoordinator.updateMemory(modelData.id, memoryText.text, memoryCategory.currentText) }
                            }
                        }
                    }
                }
            }
        }
    }
}
