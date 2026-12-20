import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Dialogs

Item {
    id: root
    required property EllaTokens theme
    signal exportReport(string title, string body)
    property var active: personalWorkspace.current
    property var task: ({})
    property var project: ({})
    property var choices: [{title:"None", id:""}].concat(personalWorkspace.tasks.filter(t => t.id !== root.task.id))
    function reviewTask(data) {
        task=data
        consent.checked=false
        importDialog.open()
        executionService.reviewTaskImport(data.id)
    }
    function editTask(data) {
        task = data || ({})
        taskName.text = task.title || ""
        due.text = task.deadline || ""
        priority.currentIndex = (task.priority || 2)-1
        criteria.text = task.criteria || ""
        repeatDays.value = task.recurrence || 0
        remind.checked = !!task.remind
        parentTask.currentIndex = Math.max(0, choices.findIndex(t => t.id === task.parent))
        prerequisite.currentIndex = Math.max(0, choices.findIndex(t => t.id === task.dependency))
        taskEditor.open()
    }
    function editProject(data) {
        project = data || ({})
        projectName.text = project.name || ""
        directory.text = project.directory || ""
        description.text = project.description || ""
        objective.text = project.objective || ""
        deadline.text = project.deadline || ""
        forge.text = project.forge_id || ""
        projectEditor.open()
    }
    function manage() { details.open() }
    function reminders() { routines.open() }

    component Panel: Dialog {
        anchors.centerIn: Overlay.overlay
        width: Math.min(680, Overlay.overlay.width - 50)
        height: Math.min(680, Overlay.overlay.height - 60)
        modal: true
        standardButtons: Dialog.Close
        background: Rectangle { color: root.theme.panel; radius: 16; border.color: root.theme.border }
    }
    component Field: EllaTextField {
        tokens: root.theme
        Layout.fillWidth: true
        Accessible.name: placeholderText
    }
    component Info: Label {
        Layout.fillWidth: true
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: root.theme.textSecondary
    }
    component ErrorText: Info {
        visible: text.length>0
        color: root.theme.dangerText
        text: personalWorkspace.error
    }

    Panel {
        id: taskEditor
        title: root.task.id ? "Task details" : "New task in " + root.active.name
        onOpened: taskName.forceActiveFocus()
        contentItem: ScrollView {
            id: taskScroll
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: taskScroll.availableWidth
                spacing: 10
                Field { id: taskName; placeholderText: "Task title"; maximumLength: 512 }
                Field { id: criteria; placeholderText: "Completion criteria"; maximumLength: 1500 }
                RowLayout {
                    Label { text: "Priority" }
                    ComboBox { id: priority; model: ["High", "Normal", "Low"] }
                    Field { id: due; placeholderText: "Due YYYY-MM-DD" }
                }
                RowLayout {
                    CheckBox { id: remind; text: "Notify in ELLA when due" }
                    Label { text: "Repeat after completion every" }
                    SpinBox { id: repeatDays; from: 0; to: 365; editable: true }
                    Label { text: "days" }
                }
                Info { text: "Use 0 for a one-time task. A new occurrence starts with no parent or dependencies." }
                GridLayout {
                    columns: 2
                    Layout.fillWidth: true
                    Label { text: "Subtask of" }
                    ComboBox { id: parentTask; Layout.fillWidth: true; textRole: "title"; valueRole: "id"; model: root.choices }
                    Label { text: "Waiting for" }
                    ComboBox { id: prerequisite; Layout.fillWidth: true; textRole: "title"; valueRole: "id"; model: root.choices }
                }
                ErrorText {}
                EllaButton {
                    tokens: root.theme; text: "Save task"; tone: "primary"
                    onClicked: if (personalWorkspace.saveTask({
                        id: root.task.id || "", title: taskName.text, deadline: due.text,
                        priority: priority.currentIndex+1, recurrence: repeatDays.value, remind: remind.checked,
                        parent: parentTask.currentValue || "", dependency: prerequisite.currentValue || "", criteria: criteria.text
                    })) taskEditor.close()
                }
                Repeater {
                    model: root.task.id ? personalWorkspace.history(root.task.id) : []
                    delegate: Info { required property var modelData; text: modelData.occurred+" UTC · "+modelData.event }
                }
            }
        }
    }
    Panel {
        id: importDialog
        title: "Review a LocalForge project draft"
        readonly property var review: executionService.draftImport
        onClosed: {
            consent.checked=false
            if (review.state!=="saving") executionService.discardTaskImport()
        }
        Connections {
            target: executionService
            function onTaskImported(projectId) { personalWorkspace.refresh() }
            function onDraftImportChanged() { consent.checked=false }
        }
        contentItem: ScrollView {
            id: importScroll
            clip: true; contentWidth: availableWidth
            ColumnLayout {
                width: importScroll.availableWidth; spacing: 12
                Info { text: importDialog.review.message || "Checking the task and repository…" }
                Info { visible: !!importDialog.review.project; text: "Workspace · "+(importDialog.review.project || "") }
                Info { visible: !!importDialog.review.repository; text: "Repository · "+(importDialog.review.repository || "") }
                Info { visible: !!importDialog.review.head; text: "Commit · "+(importDialog.review.head || "") }
                Info { visible: !!importDialog.review.stateRoot; text: "LocalForge state · "+(importDialog.review.stateRoot || "") }
                Info { text: importDialog.review.objective || ""; font.bold: true }
                Info {
                    visible: importDialog.review.state==="ready"
                    text: "Creates a LocalForge project and an integration ref under refs/localforge in this repository. Links this workspace to the new UUID. Select it in Settings before reviewing the plan. Planning and execution require separate approval."
                }
                CheckBox {
                    id: consent
                    visible: importDialog.review.state==="ready"
                    text: "I authorize creation of this draft, Git ref and workspace link."
                }
                EllaButton {
                    tokens: root.theme; text: "Create reviewed draft"; tone: "primary"
                    visible: importDialog.review.state==="ready"
                    enabled: consent.checked && !executionService.active
                    onClicked: executionService.confirmTaskImport(importDialog.review.reviewId,consent.checked)
                }
                Info { visible: importDialog.review.state==="saved"; text: "Project · "+(importDialog.review.projectId || "") }
            }
        }
    }
    Dialogs.FolderDialog {
        id: folder
        onAccepted: {
            const path = decodeURIComponent(selectedFolder.toString().replace(/^file:\/\/\//,""))
            directory.text = path
            if (!projectName.text) projectName.text = path.split("/").pop()
        }
    }
    Panel {
        id: projectEditor
        title: root.project.id ? "Edit project" : "New project"
        contentItem: ColumnLayout {
            Field { id: projectName; placeholderText: "Project name" }
            RowLayout {
                Field { id: directory; placeholderText: "Optional working directory" }
                EllaButton { tokens: root.theme; text: "Import folder"; onClicked: folder.open() }
            }
            Info { text: "Import records the directory. Add indexed sources separately. This does not start LocalForge." }
            Field { id: description; placeholderText: "Description" }
            Field { id: objective; placeholderText: "Objective" }
            Field { id: deadline; placeholderText: "Target date YYYY-MM-DD" }
            Field { id: forge; placeholderText: "Optional LocalForge project UUID" }
            ErrorText {}
            EllaButton {
                tokens: root.theme; text: "Save and open"; tone: "primary"
                onClicked: {
                    if (personalWorkspace.saveProject({id:root.project.id || "",name:projectName.text,
                            directory:directory.text,description:description.text,objective:objective.text,
                            deadline:deadline.text,forge_id:forge.text})) {
                        const saved=personalWorkspace.projects.find(p => p.name===projectName.text.trim())
                        if (saved && personalWorkspace.selectProject(saved.id)) projectEditor.close()
                    }
                }
            }
            Item { Layout.fillHeight: true }
        }
    }
    Panel {
        id: details
        title: root.active.name+" · Project overview"
        contentItem: ScrollView {
            id: projectScroll
            clip: true; contentWidth: availableWidth
            ColumnLayout {
                width: projectScroll.availableWidth; spacing: 10
                RowLayout {
                    EllaButton { tokens: root.theme; text: "New project"; onClicked: root.editProject({}) }
                    EllaButton { tokens: root.theme; text: "Edit project"; enabled: root.active.id!=="personal"; onClicked: root.editProject(root.active) }
                    EllaButton {
                        tokens: root.theme; text: "Save report…"
                        onClicked: { details.close(); root.exportReport(root.active.name+" progress",report.text) }
                    }
                    EllaButton { tokens: root.theme; text: "Copy report"; onClicked: { report.selectAll(); report.copy(); report.deselect() } }
                }
                ErrorText {}
                TextEdit {
                    id: report
                    text: personalWorkspace.report
                    textFormat: TextEdit.PlainText
                    Layout.fillWidth: true; wrapMode: TextEdit.Wrap
                    readOnly: true; selectByMouse: true; color: root.theme.textPrimary
                }
                RowLayout {
                    ComboBox { id: entryType; model: ["Decision","Milestone","Artifact"] }
                    Field { id: entry; placeholderText: "Add to the project record" }
                    EllaButton { tokens: root.theme; text: "Record"; onClicked: if (personalWorkspace.record(entryType.currentText,entry.text)) entry.clear() }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: root.active.id!=="personal"
                    Info { text: "Only linked sources enter this project's library answers." }
                    Field { id: sourceSearch; placeholderText: "Find a source by name" }
                    RowLayout {
                        ComboBox { id: sources; textRole: "path"; valueRole: "id"; Layout.fillWidth: true; Layout.minimumWidth: 0; model: details.visible ? personalWorkspace.findDocuments(sourceSearch.text) : [] }
                        EllaButton { tokens: root.theme; text: "Link"; enabled: sources.currentIndex>=0; onClicked: personalWorkspace.linkDocument(sources.currentValue,true) }
                    }
                    Repeater {
                        model: root.active.id!=="personal" ? personalWorkspace.documents : []
                        delegate: RowLayout {
                            required property var modelData
                            Info { text: modelData.name }
                            EllaButton { tokens: root.theme; text: "Unlink"; onClicked: personalWorkspace.linkDocument(modelData.id,false) }
                        }
                    }
                }
                Label { text: "Projects"; font.bold: true }
                Repeater {
                    model: personalWorkspace.projects
                    delegate: RowLayout {
                        required property var modelData
                        Info { text: modelData.name }
                        EllaButton { tokens: root.theme; text: "Switch"; enabled: !modelData.archived && !assistantCoordinator.active && !executionService.active; onClicked: personalWorkspace.selectProject(modelData.id) }
                        EllaButton { tokens: root.theme; text: modelData.archived?"Restore":"Archive"; enabled: modelData.id!==root.active.id && modelData.id!=="personal"; onClicked: personalWorkspace.archive(modelData.id,!modelData.archived) }
                    }
                }
            }
        }
    }
    Panel {
        id: routines
        title: "Local routines and reminders"
        contentItem: ScrollView {
            id: scheduleScroll
            clip: true; contentWidth: availableWidth
            ColumnLayout {
                width: scheduleScroll.availableWidth; spacing: 10
                Info { text: "ELLA checks every minute while open. Missed days produce one update on restart. Research monitoring lists recent local sources. No external actions run." }
                ComboBox { id: kind; Layout.fillWidth: true; model: ["Morning briefing","Daily plan","Weekly review","Deadline watch","Project status","Research monitoring","Commitments","End of day"] }
                RowLayout {
                    Field { id: localTime; placeholderText: "Local time HH:mm"; text: kind.currentText==="End of day"?"18:00":"08:00" }
                    Label { text: "Local time (24 hour)" }
                }
                RowLayout {
                    Field { id: start; placeholderText: "First day YYYY-MM-DD"; text: Qt.formatDate(new Date(),"yyyy-MM-dd") }
                    Label { text: "Every (days)" }
                    SpinBox { id: interval; from: 1; to: 365; value: kind.currentText==="Weekly review"?7:1; editable: true }
                    Label { text: "Runs" }
                    SpinBox { id: limit; from: 1; to: 365; editable: true }
                }
                ErrorText {}
                EllaButton { tokens: root.theme; text: "Enable this local routine"; tone: "primary"; onClicked: personalWorkspace.schedule(kind.currentText,start.text,interval.value,limit.value,localTime.text) }
                Repeater {
                    model: personalWorkspace.routines
                    delegate: RowLayout {
                        required property var modelData
                        Info { text: modelData.kind+" · "+(modelData.remaining?modelData.due+" "+modelData.localTime+" · "+modelData.remaining+" left":"Inactive") }
                        EllaButton { tokens: root.theme; text: "Cancel"; enabled: modelData.remaining>0; onClicked: personalWorkspace.schedule(modelData.kind,modelData.due,modelData.interval,0,modelData.localTime) }
                    }
                }
                Repeater {
                    model: personalWorkspace.notices
                    delegate: ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        Info { text: modelData.created+" UTC · "+modelData.body; font.bold: !modelData.seen }
                        RowLayout {
                            EllaButton { tokens: root.theme; text: "Mark read"; visible: !modelData.seen; onClicked: personalWorkspace.dismiss(modelData.id) }
                            EllaButton {
                                tokens: root.theme; text: "Save a copy…"
                                onClicked: { routines.close(); root.exportReport(root.active.name+" "+modelData.due, modelData.body) }
                            }
                        }
                    }
                }
            }
        }
    }
}
