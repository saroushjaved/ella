pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    property EllaTokens tokens: EllaTokens {}
    property string draftId: ""
    property string savedText: ""
    readonly property var current: integrationService.providers[services.currentIndex] || ({})
    readonly property var review: integrationService.preview
    readonly property bool dirty: body.text !== savedText
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    width: Math.min(780, parent.width - 48)
    height: Math.min(720, parent.height - 48)
    padding: 20
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { color: dialog.tokens.panel; border.color: dialog.tokens.border; radius: 18 }

    function prepareDraft(kind, sourceText) {
        open()
        tabs.currentIndex = 0
        if (!dirty) {
            const which = types.model.indexOf(kind)
            types.currentIndex = which < 0 ? 0 : which
            source.text = sourceText
            compose()
        }
    }
    function compose() {
        const text = integrationService.compose(types.currentText, source.text)
        if (text) {
            draftId = ""
            savedText = ""
            body.text = text
        }
    }
    function resetDraft() {
        draftId = ""
        savedText = ""
        source.clear()
        body.clear()
    }
    onClosed: {
        token.clear()
        query.clear()
        integrationService.cancel()
        integrationService.clearResults()
    }

    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Label {
                text: "Drafts & connections"
                color: dialog.tokens.textPrimary
                font.pixelSize: 23
                font.bold: true
                Layout.fillWidth: true
            }
            EllaButton { tokens: dialog.tokens; text: "Close"; onClicked: dialog.close() }
        }
        TabBar {
            id: tabs
            Layout.fillWidth: true
            TabButton { text: "Write locally" }
            TabButton { text: "Search connected services" }
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabs.currentIndex
            ColumnLayout {
                spacing: 8
                RowLayout {
                    ComboBox {
                        id: types
                        Layout.preferredWidth: 164
                        model: ["Reply", "Summary", "Client update", "Proposal", "Meeting", "Follow-ups", "Action items"]
                        Accessible.name: "Draft type"
                    }
                    ComboBox {
                        id: saved
                        Layout.fillWidth: true
                        model: integrationService.drafts
                        textRole: "kind"
                        enabled: count > 0 && !dialog.dirty
                        Accessible.name: "Open a saved draft"
                        displayText: "Open saved drafts (" + count + ")"
                        delegate: ItemDelegate {
                            required property var modelData
                            width: saved.width
                            text: modelData.kind + " · " + Qt.formatDateTime(new Date(modelData.updated), "dd MMM yyyy  hh:mm")
                        }
                        onActivated: function(index) {
                            const draft = model[index]
                            const text = integrationService.loadDraft(draft.id)
                            if (!text) return
                            source.clear()
                            types.currentIndex = types.model.indexOf(draft.kind)
                            dialog.draftId = draft.id
                            dialog.savedText = text
                            body.text = text
                        }
                    }
                    EllaButton {
                        tokens: dialog.tokens
                        text: dialog.dirty ? "Discard edits" : "Clear"
                        onClicked: dialog.dirty ? discard.open() : dialog.resetDraft()
                    }
                }
                ScrollView {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 112
                    clip: true
                    TextArea {
                        id: source
                        Accessible.name: "Source notes"
                        placeholderText: "Paste an email, client brief or meeting notes."
                        textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.Wrap
                        selectByMouse: true
                        color: dialog.tokens.textPrimary
                    }
                }
                RowLayout {
                    EllaButton {
                        tokens: dialog.tokens
                        text: "Prepare draft"
                        enabled: !!source.text.trim() && !dialog.dirty
                        onClicked: dialog.compose()
                    }
                    Label {
                        Layout.fillWidth: true
                        text: dialog.dirty ? "Save or discard edits before starting another draft."
                                           : "Local templates use key sentences from your text. Nothing is sent."
                        color: dialog.tokens.textSecondary
                        wrapMode: Text.WordWrap
                    }
                }
                ScrollView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    TextArea {
                        id: body
                        Accessible.name: "Editable draft"
                        placeholderText: "Write directly here or prepare a draft above."
                        textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.Wrap
                        selectByMouse: true
                        color: dialog.tokens.textPrimary
                    }
                }
                RowLayout {
                    EllaButton {
                        tokens: dialog.tokens
                        text: "Save draft"
                        tone: "primary"
                        enabled: !!body.text.trim()
                        onClicked: {
                            const id = integrationService.saveDraft(dialog.draftId, types.currentText, body.text)
                            if (id) {
                                dialog.draftId = id
                                dialog.savedText = body.text
                            }
                        }
                    }
                    EllaButton {
                        tokens: dialog.tokens
                        text: "Copy"
                        enabled: !!body.text
                        onClicked: { body.selectAll(); body.copy(); body.deselect() }
                    }
                    Item { Layout.fillWidth: true }
                    EllaButton {
                        tokens: dialog.tokens
                        tone: "danger"
                        text: "Delete saved draft"
                        visible: !!dialog.draftId
                        onClicked: remove.open()
                    }
                }
            }
            ColumnLayout {
                spacing: 10
                RowLayout {
                    ComboBox {
                        id: services
                        objectName: "serviceSelector"
                        Layout.preferredWidth: 212
                        Component.onCompleted: model = integrationService.providers.map(function(item) { return item.name })
                        enabled: !integrationService.busy
                        Accessible.name: "Service"
                        onActivated: {
                            token.clear()
                            query.clear()
                            integrationService.clearResults()
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        text: dialog.current.state || ""
                        color: dialog.tokens.textSecondary
                        wrapMode: Text.WordWrap
                    }
                }
                Label {
                    text: dialog.current.scope || ""
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: dialog.tokens.textPrimary
                }
                RowLayout {
                    visible: dialog.current.id !== "browser"
                    enabled: !integrationService.busy
                    EllaTextField {
                        id: token
                        tokens: dialog.tokens
                        Layout.fillWidth: true
                        echoMode: TextInput.Password
                        maximumLength: 4096
                        Accessible.name: "Read-only access token"
                        placeholderText: "Read-only access token"
                    }
                    EllaButton {
                        tokens: dialog.tokens
                        text: dialog.current.stored ? "Replace" : "Save token"
                        enabled: !!token.text
                        onClicked: {
                            integrationService.setCredential(dialog.current.id, token.text)
                            token.clear()
                        }
                    }
                    EllaButton {
                        tokens: dialog.tokens
                        text: "Disconnect"
                        enabled: !!dialog.current.stored
                        onClicked: integrationService.disconnectProvider(dialog.current.id)
                    }
                }
                RowLayout {
                    EllaTextField {
                        id: query
                        Layout.fillWidth: true
                        enabled: !integrationService.busy
                        tokens: dialog.tokens
                        placeholderText: "Search phrase"
                        Accessible.name: "Search phrase"
                        maximumLength: 256
                        onTextChanged: integrationService.discardPreview()
                    }
                    EllaButton {
                        tokens: dialog.tokens
                        text: integrationService.busy ? "Cancel" : "Preview"
                        enabled: integrationService.busy || !!query.text.trim()
                        onClicked: integrationService.busy ? integrationService.cancel()
                                                           : integrationService.prepare(dialog.current.id, query.text)
                    }
                }
                Label {
                    visible: !!dialog.review.id
                    Layout.fillWidth: true
                    color: dialog.tokens.warningText
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: "Share " + (dialog.review.message ? "message ID " : "search ")
                        + "“" + (dialog.review.query || "") + "” with " + (dialog.review.host || "") + "?"
                }
                RowLayout {
                    visible: !!dialog.review.id
                    EllaButton {
                        tokens: dialog.tokens
                        tone: "primary"
                        text: dialog.review.provider === "browser" ? "Open browser once" : "Allow one read"
                        onClicked: integrationService.confirm(dialog.review.id)
                    }
                    EllaButton { tokens: dialog.tokens; text: "Dismiss"; onClicked: integrationService.discardPreview() }
                }
                ListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 6
                    model: integrationService.results
                    delegate: RowLayout {
                        id: resultRow
                        required property var modelData
                        width: ListView.view.width
                        Label {
                            Layout.fillWidth: true
                            text: resultRow.modelData.text
                            wrapMode: Text.Wrap
                            textFormat: Text.PlainText
                            color: dialog.tokens.textPrimary
                        }
                        EllaButton {
                            tokens: dialog.tokens
                            text: resultRow.modelData.messageId ? "Review snippet request" : "Use in draft"
                            enabled: !!resultRow.modelData.messageId || !dialog.dirty
                            onClicked: {
                                if (resultRow.modelData.messageId) integrationService.prepareMessage(resultRow.modelData.messageId)
                                else {
                                    tabs.currentIndex = 0
                                    source.text = resultRow.modelData.text
                                }
                            }
                        }
                    }
                }
            }
        }
        Label {
            Layout.fillWidth: true
            color: dialog.tokens.textSecondary
            text: integrationService.status || "Saved drafts and credentials are protected by your Windows account."
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
        }
    }
    Dialog {
        id: discard
        title: "Discard unsaved edits?"
        anchors.centerIn: parent
        modal: true
        standardButtons: Dialog.Discard | Dialog.Cancel
        onDiscarded: dialog.resetDraft()
    }
    Dialog {
        id: remove
        title: "Delete this saved draft?"
        anchors.centerIn: parent
        modal: true
        standardButtons: Dialog.Yes | Dialog.Cancel
        onAccepted: if (integrationService.removeDraft(dialog.draftId)) dialog.resetDraft()
    }
}
