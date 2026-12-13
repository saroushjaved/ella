import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    required property bool darkMode
    signal openSource(int fileId, var anchor)
    signal openSettings()
    signal addSources()
    signal executionDraftRequested(var draft)
    property string initialQuestion: ""
    property bool focusComposer: false
    property bool showMemoryOnOpen: false
    property string submittedQuestion: ""
    Connections {
        target: assistantService
        function onRequestStateChanged() {
            if (["failed", "cancelled"].includes(assistantService.requestState) && !composer.text.length)
                composer.text = root.submittedQuestion
            if (["failed", "cancelled", "succeeded"].includes(assistantService.requestState))
                root.submittedQuestion = ""
        }
    }

    Component.onCompleted: {
        if (showMemoryOnOpen) Qt.callLater(function() { memoryDialog.open() })
        if (initialQuestion.length > 0) {
            composer.text = initialQuestion
            if (composer.enabled) root.submit()
        }
        if (focusComposer && composer.enabled) composer.forceActiveFocus()
    }

    readonly property string conversationTitle: {
        const conversation = assistantCoordinator.conversations.find(item => item.id === assistantCoordinator.currentConversationId)
        return conversation && conversation.title ? conversation.title : "Assistant"
    }
    property string suggestionMessageId: ""
    EllaTokens { id: theme; darkMode: root.darkMode }

    TextEdit { id: clipboardBuffer; visible: false; textFormat: TextEdit.PlainText }
    function copyAnswer(answer) {
        clipboardBuffer.text = answer
        clipboardBuffer.selectAll()
        clipboardBuffer.copy()
        clipboardBuffer.clear()
    }

    function citationAnchor(citation) {
        try { return JSON.parse(citation.locatorJson || "{}") } catch (error) { return ({}) }
    }
    function submit() {
        const question = composer.text.trim()
        if (!question) return
        submittedQuestion = question
        if (assistantCoordinator.submit(question, intentPicker.currentValue)) composer.clear()
        if (!assistantCoordinator.active) submittedQuestion = ""
    }
    function proposeMemory(messageId) { suggestionMessageId = messageId; suggestionText.clear(); suggestionRationale.clear(); suggestionDialog.open(); suggestionText.forceActiveFocus() }

    RowLayout {
        anchors.fill: parent; anchors.margins: 24; spacing: 18

        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 0; spacing: 14
            RowLayout {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                Label {
                    Layout.fillWidth: true
                    text: root.conversationTitle
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: theme.textPrimary
                    font.pixelSize: 28
                    font.weight: Font.DemiBold
                }
                EllaButton {
                    id: assistantOptions
                    tokens: theme; text: "..."
                    Accessible.name: "Conversation options"
                    fillColor: "transparent"; borderLine: "transparent"
                    onClicked: assistantMenu.open()
                    Menu {
                        id: assistantMenu
                        y: assistantOptions.height
                        MenuItem { text: "Conversations"; onTriggered: conversationDialog.open() }
                        MenuItem { text: "Activity"; onTriggered: activityDialog.open() }
                        MenuItem { text: "Memory"; onTriggered: memoryDialog.open() }
                        MenuItem { text: "Execution drafts"; onTriggered: draftsPopup.open() }
                        MenuItem { text: "Provider settings"; onTriggered: root.openSettings() }
                    }
                }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: theme.border }

            EllaPanel {
                visible: assistantService.simulationMode || !assistantService.available
                tokens: theme; fillColor: theme.warningBg; borderLine: theme.warningBorder; Layout.fillWidth: true; implicitHeight: setupRow.implicitHeight + 28
                RowLayout {
                    id: setupRow; anchors.fill: parent; anchors.margins: 14; spacing: 14
                    Label { Layout.fillWidth: true; Layout.minimumWidth: 0; text: assistantService.simulationMode ? "Choose Qwen, Hybrid, or another provider in Settings to ask a question." : assistantService.statusMessage; color: theme.warningText; wrapMode: Text.WordWrap }
                    EllaButton { tokens: theme; text: "Open settings"; onClicked: root.openSettings() }
                }
            }

            Item {
                Layout.fillWidth: true; Layout.fillHeight: true
                ScrollView {
                    id: transcript; anchors.fill: parent; anchors.margins: 10; contentWidth: availableWidth; clip: true
                    ColumnLayout {
                        width: Math.min(transcript.availableWidth, 1040); x: (transcript.availableWidth - width) / 2; spacing: 24
                        Item { visible: assistantCoordinator.messages.length === 0; Layout.fillWidth: true; Layout.preferredHeight: Math.max(220, transcript.availableHeight - 20)
                            ColumnLayout { anchors.centerIn: parent; width: Math.min(500, parent.width - 40); spacing: 12
                                Label { Layout.alignment: Qt.AlignHCenter; text: "Start a conversation"; color: theme.textPrimary; font.pixelSize: 24; font.bold: true }
                                Label { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; text: "Ask a general question or choose Library for an answer with sources."; color: theme.textSecondary; wrapMode: Text.WordWrap; lineHeight: 1.25 }
                            }
                        }
                        Repeater {
                            model: assistantCoordinator.messages
                            delegate: Rectangle {
                                required property var modelData
                                Layout.alignment: modelData.role === "user" ? Qt.AlignRight : Qt.AlignLeft
                                Layout.preferredWidth: modelData.role === "user" ? Math.min(parent.width * 0.78, messageBody.implicitWidth + 32) : parent.width
                                implicitHeight: messageColumn.implicitHeight + 24; radius: 16
                                color: modelData.role === "user" ? theme.panelMuted : "transparent"
                                border.color: "transparent"
                                ColumnLayout {
                                    id: messageColumn; anchors.fill: parent; anchors.margins: 12; spacing: 9
                                    RowLayout { Layout.fillWidth: true
                                        Label { visible: modelData.role !== "user"; text: "∞  ELLA"; color: theme.accent; font.bold: true; font.pixelSize: 20; Layout.fillWidth: true }
                                        Label { visible: modelData.status !== "completed"; text: modelData.status; color: modelData.status === "failed" ? theme.dangerText : theme.textMuted; font.pixelSize: 11 }
                                    }
                                    Label {
                                        Layout.fillWidth: true
                                        visible: modelData.role === "assistant" && Boolean(modelData.intent)
                                        text: (modelData.intent === "library" ? "Library" : "Chat") + " · "
                                            + (modelData.provider === "local" ? "Local" : modelData.provider)
                                            + (modelData.routeReason === "hybrid_failed" ? " · Hybrid fallback" : "")
                                            + (modelData.routeReason === "private_context" ? " · Private context" : "")
                                            + (modelData.externalAttempt ? " · External request" : "")
                                        color: theme.textSecondary; font.pixelSize: 12
                                    }
                                    Label { id: messageBody; Layout.fillWidth: true; font.pixelSize: 19; text: modelData.content || (modelData.status === "pending" ? "Waiting for the configured provider…" : ""); color: theme.textPrimary; wrapMode: Text.WordWrap; textFormat: Text.PlainText; lineHeight: 1.2 }
                                    Flow {
                                        Layout.fillWidth: true; spacing: 8; visible: modelData.citations && modelData.citations.length > 0
                                        Repeater {
                                            model: modelData.citations || []
                                            delegate: EllaButton { required property var modelData; tokens: theme; text: "Source " + (modelData.ordinal + 1) + " · " + modelData.title; Accessible.description: "Open cited source"; onClicked: root.openSource(Number(modelData.fileId), root.citationAnchor(modelData)) }
                                        }
                                    }
                                    RowLayout {
                                        visible: modelData.role === "assistant" && modelData.status === "completed"
                                        EllaButton {
                                            tokens: theme; text: ""; font.family: "Segoe MDL2 Assets"
                                            Accessible.name: "Copy answer"; fillColor: "transparent"; borderLine: "transparent"
                                            onClicked: root.copyAnswer(modelData.content)
                                        }
                                        EllaButton {
                                            tokens: theme; text: "Suggest memory"; fillColor: "transparent"; borderLine: "transparent"
                                            onClicked: root.proposeMemory(modelData.id)
                                        }
                                    }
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
                tokens: theme; fillColor: theme.panelSoft; borderLine: theme.accentBorder; Layout.alignment: Qt.AlignHCenter; Layout.preferredWidth: Math.min(parent.width, 1040); implicitHeight: composerColumn.implicitHeight + 24
                ColumnLayout {
                    id: composerColumn; anchors.fill: parent; anchors.margins: 12; spacing: 10
                    TextArea { id: composer; Layout.fillWidth: true; implicitHeight: 76; enabled: !assistantCoordinator.active; font.pixelSize: 20; placeholderText: intentPicker.currentValue === "execution" ? "Describe an execution draft…" : "Ask a follow-up…"; wrapMode: TextEdit.Wrap; color: theme.textPrimary; placeholderTextColor: theme.textMuted; Accessible.name: intentPicker.currentValue === "execution" ? "Execution draft objective" : "Assistant question"; background: Item {} Keys.onPressed: function(event) { if (!(event.modifiers & Qt.ShiftModifier) && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) { root.submit(); event.accepted = true } } }
                    RowLayout { Layout.fillWidth: true; Layout.minimumWidth: 0
                        EllaButton { tokens: theme; text: "+"; Accessible.name: "Add sources"; fillColor: "transparent"; borderLine: "transparent"; onClicked: root.addSources() }
                        EllaButton { tokens: theme; text: assistantService.simulationMode ? "Set up provider" : (assistantService.configuration.mode === "hybrid" ? "Hybrid" : assistantService.configuration.mode) + "  " + "⌄"; onClicked: root.openSettings() }
                        ComboBox { id: intentPicker; textRole: "label"; valueRole: "value"; model: [{label:"Auto",value:"auto"},{label:"Chat",value:"chat"},{label:"Library",value:"library"},{label:"Prepare execution draft",value:"execution"}]; Accessible.name: "Assistant intent" }
                        Label { Layout.fillWidth: true; Layout.minimumWidth: 0; text: intentPicker.currentValue === "execution" ? "Creates a draft only; separate confirmation remains required" : "Enter to send · Shift+Enter for a new line"; color: theme.textMuted; font.pixelSize: 11; elide: Text.ElideRight }
                        EllaButton { tokens: theme; text: "Cancel"; visible: assistantCoordinator.active; tone: "danger"; onClicked: assistantCoordinator.cancel() }
                        EllaButton { tokens: theme; text: intentPicker.currentValue === "execution" ? "Save draft" : "↑"; Accessible.name: intentPicker.currentValue === "execution" ? "Save draft" : "Ask ELLA"; radiusValue: 22; tone: "primary"; enabled: composer.text.trim().length > 0 && !assistantCoordinator.active; onClicked: root.submit() }
                    }
                }
            }
        }
    }

    Popup {
        id: draftsPopup
        anchors.centerIn: Overlay.overlay
        modal: true
        width: Math.min(540, root.width - 40)
        height: Math.min(480, root.height - 36)
        padding: 0
            EllaPanel {
                tokens: theme; anchors.fill: parent
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: 16; spacing: 12
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: "Execution drafts"; color: theme.textPrimary; font.pixelSize: 16; font.bold: true; Layout.fillWidth: true }
                        EllaButton { tokens: theme; text: "+ New"; Accessible.description: "Start a new assistant conversation"; enabled: !assistantCoordinator.active; onClicked: assistantCoordinator.newConversation() }
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: theme.border }
                    ScrollView {
                        Layout.fillWidth: true; Layout.fillHeight: true; contentWidth: availableWidth
                        ColumnLayout {
                            width: parent.width; spacing: 6
                            Repeater {
                                model: assistantCoordinator.executionDrafts
                                delegate: Rectangle { required property var modelData; Layout.fillWidth: true; implicitHeight: draftColumn.implicitHeight + 24; radius: 12; color: theme.warningBg; border.color: theme.warningBorder
                                    ColumnLayout { id: draftColumn; anchors.fill: parent; anchors.margins: 12; spacing: 8
                                        RowLayout { Layout.fillWidth: true
                                            Label { text: "Execution draft"; color: theme.warningText; font.bold: true; Layout.fillWidth: true }
                                            Label { text: modelData.status; color: theme.warningText; font.pixelSize: 11 }
                                        }
                                        Label { Layout.fillWidth: true; text: modelData.objective; color: theme.textPrimary; wrapMode: Text.WordWrap }
                                        Label { Layout.fillWidth: true; text: "Draft only — opening the Workspace does not authorize or start a run."; color: theme.warningText; font.pixelSize: 11; wrapMode: Text.WordWrap }
                                        EllaButton { visible: modelData.status === "draft"; tokens: theme; text: "Review in Workspace"; onClicked: { const draft=assistantCoordinator.handoffExecutionDraft(modelData.id); if (draft.id) root.executionDraftRequested(draft) } }
                                    }
                                }
                            }
                            Label { visible: assistantCoordinator.executionDrafts.length === 0; Layout.fillWidth: true; text: "No execution drafts yet."; color: theme.textMuted; wrapMode: Text.WordWrap; topPadding: 12 }
                        }
                    }
                }
            }
    }

    Dialog {
        id: conversationDialog
        title: "Conversations"
        anchors.centerIn: Overlay.overlay
        modal: true
        width: Math.min(560, root.width - 40)
        height: Math.min(500, root.height - 45)
        standardButtons: Dialog.Close
        contentItem: ListView {
            clip: true
            model: assistantCoordinator.conversations
            delegate: ItemDelegate {
                required property var modelData
                width: ListView.view.width
                text: modelData.title || "Untitled conversation"
                enabled: !assistantCoordinator.active
                onClicked: { assistantCoordinator.openConversation(modelData.id); conversationDialog.close() }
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
