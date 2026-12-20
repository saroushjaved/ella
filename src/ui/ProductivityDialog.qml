import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

Popup {
    id: root
    property bool darkMode: false
    property var selected: []
    property bool editing: false
    property string savedPath: ""
    property string saveProject: ""
    property string recordError: ""
    readonly property bool locked: productivityService.busy || productivityService.preview.length > 0
    readonly property var suffixes: ["md", "txt", "docx", "pdf", "csv", "xlsx", "pptx"]
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(parent.width - 32, 870)
    height: Math.min(parent.height - 36, 740)
    padding: 22
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    onClosed: {
        if (locked) productivityService.cancel()
        selected = []
    }
    background: Rectangle { radius: 18; color: theme.panel; border.color: theme.border }
    EllaTokens { id: theme; darkMode: root.darkMode }

    function openDraft(title, body) {
        if (locked) productivityService.cancel()
        savedPath = ""
        recordError = ""
        editing = true
        fileName.text = String(title || "Draft").replace(/[\\/:*?"<>|]/g,"-").slice(0,96)
        format.currentIndex = 0
        editor.text = body || ""
        open()
    }
    function updateSelection(name, enabled) {
        const names = selected.filter(v => v !== name)
        if (enabled) names.push(name)
        selected = names
    }
    FolderDialog {
        id: folderDialog
        title: "Allow access to a work folder"
        onAccepted: {
            root.selected = []
            productivityService.chooseFolder(selectedFolder)
        }
    }
    Connections {
        target: productivityService
        function onDocumentCreated(path) {
            if (root.saveProject === personalWorkspace.current.id) root.savedPath=path
        }
        function onDraftReady(filename, content) {
            root.savedPath=""
            format.currentIndex = root.suffixes.indexOf(filename.split(".").pop())
            fileName.text = filename.slice(0,filename.lastIndexOf("."))
            editor.text = content
            root.editing = true
        }
    }

    Connections {
        target: personalWorkspace
        function onProjectChanged() {
            root.savedPath=""
            root.saveProject=""
            root.recordError=""
            root.selected=[]
            root.editing=false
            editor.clear()
            fileName.clear()
        }
    }
    contentItem: ColumnLayout {
        spacing: 10
        RowLayout {
            Label { text: "Files and documents"; Layout.fillWidth: true; font.pixelSize: 23; color: theme.textPrimary }
            EllaButton { tokens: theme; text: root.editing ? "See files" : "Write a document"; enabled: !root.locked; onClicked: root.editing = !root.editing }
            EllaButton { tokens: theme; text: "Close"; onClicked: root.close() }
        }
        RowLayout {
            Layout.fillWidth: true
            EllaButton { tokens: theme; text: "Choose folder…"; enabled: !root.locked; onClicked: folderDialog.open() }
            Label {
                text: productivityService.folder || "Select a local work folder to scan or save."
                Layout.fillWidth: true; color: theme.textSecondary; elide: Text.ElideMiddle; textFormat: Text.PlainText
            }
            EllaButton { tokens: theme; text: "Undo…"; enabled: !root.locked && productivityService.canUndo; onClicked: productivityService.previewUndo() }
        }
        ColumnLayout {
            visible: !root.editing
            enabled: !root.locked
            Layout.fillWidth: true; Layout.fillHeight: true
            Label { text: "Direct files up to 64 MiB. Select one to rename or several to move."; color: theme.textSecondary; wrapMode: Text.WordWrap; Layout.fillWidth: true }
            RowLayout {
                EllaTextField {
                    id: filter
                    tokens: theme
                    Layout.fillWidth: true
                    placeholderText: "Filter filenames"
                    onTextChanged: root.selected = []
                }
                CheckBox {
                    id: duplicates
                    text: "Duplicates only"
                    palette.windowText: theme.textPrimary
                    onToggled: root.selected = []
                }
                EllaButton {
                    tokens: theme; text: "Rescan"; enabled: !!productivityService.folder
                    onClicked: { root.selected = []; productivityService.chooseFolder(productivityService.folder) }
                }
            }
            ListView {
                id: listing
                clip: true
                Layout.fillWidth: true; Layout.fillHeight: true
                model: productivityService.files.filter(f => (!duplicates.checked || f.duplicateOf)
                                                       && f.name.toLowerCase().includes(filter.text.toLowerCase()))
                ScrollBar.vertical: ScrollBar {}
                delegate: RowLayout {
                    required property var modelData
                    width: listing.width - 18
                    CheckBox {
                        checked: root.selected.includes(modelData.name)
                        Accessible.name: modelData.name
                        onToggled: root.updateSelection(modelData.name, checked)
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Label { text: modelData.name; textFormat: Text.PlainText; color: theme.textPrimary; Layout.fillWidth: true; elide: Text.ElideMiddle }
                        Label { visible: !!modelData.duplicateOf; text: "Matches " + modelData.duplicateOf; textFormat: Text.PlainText; color: theme.textSecondary; Layout.fillWidth: true; elide: Text.ElideMiddle }
                    }
                    Label { text: Number(modelData.bytes).toLocaleString() + " bytes"; color: theme.textMuted }
                    EllaButton {
                        tokens: theme; text: "Edit copy"; enabled: modelData.editable
                        onClicked: productivityService.loadDraft(modelData.name)
                    }
                }
            }
            RowLayout {
                Label { text: root.selected.length + " selected"; color: theme.textSecondary }
                EllaTextField { id: destination; tokens: theme; Layout.fillWidth: true; placeholderText: "New filename or subfolder name" }
                EllaButton { tokens: theme; text: "Rename…"; enabled: root.selected.length === 1 && !!destination.text; onClicked: productivityService.previewRename(root.selected[0],destination.text) }
                EllaButton { tokens: theme; text: "Move…"; enabled: root.selected.length > 0 && !!destination.text; onClicked: productivityService.previewMove(root.selected,destination.text) }
            }
        }
        ColumnLayout {
            visible: root.editing
            enabled: !root.locked
            Layout.fillWidth: true; Layout.fillHeight: true
            RowLayout {
                EllaTextField { id: fileName; tokens: theme; Layout.fillWidth: true; placeholderText: "New filename without extension"; maximumLength: 160 }
                ComboBox { id: format; model: root.suffixes; Accessible.name: "Output format" }
                EllaButton {
                    tokens: theme; text: "Preview save…"
                    enabled: !!productivityService.folder && !!editor.text.trim() && !!fileName.text.trim()
                    onClicked: productivityService.previewDocument(fileName.text.trim() + "." + format.currentText, editor.text)
                }
            }
            RowLayout {
                Label { text: "Start a blank draft with"; color: theme.textSecondary }
                ComboBox { id: template; model: ["Technical report","Project proposal","Meeting notes","Progress report"]; Accessible.name: "Template" }
                EllaButton {
                    tokens: theme; text: "Insert headings"; enabled: !editor.text
                    onClicked: {
                        const sections = [["Objective","Method","Results","Limitations","Recommendations"],
                                          ["Scope","Deliverables","Schedule","Fees","Acceptance criteria"],
                                          ["Attendees","Agenda","Decisions","Action items","Next meeting"],
                                          ["Completed","In progress","Blockers","Next steps"]]
                        editor.text = "# " + template.currentText + "\n\n## " + sections[template.currentIndex].join("\n\n## ") + "\n"
                    }
                }
            }
            Label {
                Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textSecondary
                text: format.currentText === "pptx" ? "First line is the title. Separate slides with --- on a line by itself."
                    : ["csv","xlsx"].includes(format.currentText) ? "Use comma-separated rows. Text only, one sheet. Formula-like CSV values are escaped."
                    : "Save a fresh copy from text. Original layouts, images and formatting are omitted."
            }
            ScrollView {
                Layout.fillWidth: true; Layout.fillHeight: true
                TextArea {
                    id: editor
                    color: theme.textPrimary; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText
                    placeholderText: "Write or paste content here"
                    placeholderTextColor: theme.textMuted
                    selectByMouse: true
                    Accessible.name: "Document content"
                    background: Rectangle { radius: 8; color: theme.bg; border.color: theme.border }
                }
            }
        }
        Label { Layout.fillWidth: true; text: productivityService.status; textFormat: Text.PlainText; wrapMode: Text.WordWrap; color: theme.textSecondary; visible: !!text }
        RowLayout {
            visible: !!root.savedPath && !root.locked
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true; color: theme.textSecondary; textFormat: Text.PlainText
                text: root.recordError || root.savedPath; elide: Text.ElideMiddle
            }
            EllaButton {
                tokens: theme; text: "Record in "+personalWorkspace.current.name
                onClicked: {
                    if (root.saveProject !== personalWorkspace.current.id) return
                    if (personalWorkspace.record("Artifact",root.savedPath)) root.savedPath=""
                    else root.recordError=personalWorkspace.error
                }
            }
        }
        ListView {
            id: changes
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(110,contentHeight)
            visible: count > 0
            clip: true
            model: productivityService.preview
            ScrollBar.vertical: ScrollBar {}
            delegate: Label {
                required property var modelData
                text: (modelData.from || "Create") + " → " + modelData.to + (modelData.bytes ? "  ·  " + modelData.bytes + " bytes" : "")
                textFormat: Text.PlainText; color: theme.textPrimary; width: changes.width - 14; wrapMode: Text.WrapAnywhere
            }
        }
        RowLayout {
            visible: root.locked
            Layout.fillWidth: true
            BusyIndicator { running: productivityService.busy; visible: running; implicitWidth: 25; implicitHeight: 25 }
            Item { Layout.fillWidth: true }
            EllaButton { tokens: theme; text: "Cancel"; onClicked: productivityService.cancel() }
            EllaButton {
                tokens: theme; tone: "primary"; text: "Apply " + changes.count + (changes.count === 1 ? " change" : " changes")
                enabled: changes.count > 0 && !productivityService.busy
                onClicked: {
                    root.selected=[]
                    root.savedPath=""
                    root.recordError=""
                    root.saveProject=personalWorkspace.current.id
                    productivityService.apply()
                }
            }
        }
    }
}
