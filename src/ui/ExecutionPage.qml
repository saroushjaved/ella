import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore

Item {
    id: root
    required property bool darkMode
    property var initialDraft: ({})
    EllaTokens { id: theme; darkMode: root.darkMode }
    signal exportReport(string title, string body)
    WorkspaceDialogs {
        id: manager; theme: root.pageTheme
        onExportReport: function(title,body) { root.exportReport(title,body) }
    }
    readonly property EllaTokens pageTheme: theme
    readonly property var boardTasks: personalWorkspace.tasks
    readonly property var activeProjects: personalWorkspace.projects.filter(p => !p.archived)
    property string taskTitle: ""
    function editFirstTask() { manager.editTask(boardTasks[0] || {}) }
    function reviewRun() { runDialog.open() }
    function openRoutines() { manager.reminders() }
    function manageProjects(request) {
        if (request && /^create project\b/i.test(request) && !executionService.active && !assistantCoordinator.active)
            manager.editProject({name:request.replace(/^create project[: ]*/i,"")})
        else manager.manage()
    }
    property bool boardView: true
    readonly property var lanes: [
        {key:"todo", label:"To do", color:"#aa6b97"},
        {key:"doing", label:"In progress", color:"#ffa879"},
        {key:"done", label:"Done", color:"#66c7ba"}
    ]

    function laneTasks(lane) { return boardTasks.filter(item => item.status === lane) }
    function moveTask(id,status) { personalWorkspace.moveTask(id,status) }
    function removeTask(id) { personalWorkspace.moveTask(id,"remove") }
    Connections {
        target: personalWorkspace
        function onProjectChanged() { confirmation.checked = false; root.initialDraft = ({}) }
    }
    Component.onCompleted: {
        if (!executionService.simulationMode && executionService.available) executionService.prepareRealRun()
        if (initialDraft.id) runDialog.open()
        if (taskTitle) Qt.callLater(function() { manager.editTask({title:root.taskTitle}) })
    }
    Connections {
        target: executionService
        function onProjectSnapshotChanged() { confirmation.checked = false }
        function onConnectionStateChanged() { if (!executionService.simulationMode && executionService.available) executionService.prepareRealRun() }
    }
    ScrollView {
        id: boardScroll
        anchors.fill: parent
        leftPadding: 32; rightPadding: 32
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            width: boardScroll.availableWidth
            spacing: 19
            RowLayout {
                Layout.fillWidth: true
                Label { text: "Workspace"; Layout.fillWidth: true; font.pixelSize: 38; font.weight: Font.DemiBold; color: theme.textPrimary }
                EllaButton { tokens: theme; text: "Reminders"; onClicked: manager.reminders() }
                EllaButton { tokens: theme; text: "+  New task"; tone: "primary"; radiusValue: 22; onClicked: manager.editTask({}) }
            }
            RowLayout {
                Layout.fillWidth: true
                ComboBox {
                    id: picker; textRole: "name"; valueRole: "id"; model: root.activeProjects
                    Layout.fillWidth: true; Accessible.name: "Active project"
                    currentIndex: root.activeProjects.findIndex(p => p.id===personalWorkspace.current.id)
                    enabled: !assistantCoordinator.active && !executionService.active
                    onActivated: personalWorkspace.selectProject(currentValue)
                }
                EllaButton { tokens: theme; text: "Overview"; onClicked: manager.manage() }
                EllaButton { tokens: theme; text: "+ Project"; enabled: picker.enabled; onClicked: manager.editProject({}) }
                EllaButton { tokens: theme; text: executionService.active ? "View active run" : "Run controls"; onClicked: runDialog.open() }
            }
            RowLayout {
                BoardTab { text: "Board"; selected: root.boardView; onClicked: root.boardView = true }
                BoardTab { text: "List"; selected: !root.boardView; onClicked: root.boardView = false }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: theme.border }
            Label { visible: !!text; text: personalWorkspace.error; Layout.fillWidth: true; color: theme.dangerText; wrapMode: Text.Wrap }
            GridLayout {
                Layout.fillWidth: true
                columns: root.boardView && root.width>780 ? 3 : 1
                columnSpacing: 13; rowSpacing: 13
                Repeater {
                    model: root.lanes
                    delegate: Rectangle {
                        id: lane
                        required property var modelData
                        readonly property var entries: root.laneTasks(modelData.key)
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        implicitHeight: Math.max(root.boardView ? 330 : 80, laneBody.implicitHeight + 26)
                        radius: 14; color: theme.panel
                        ColumnLayout {
                            id: laneBody
                            anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                            anchors.margins: 13; spacing: 10
                            RowLayout {
                                Layout.fillWidth: true
                                Rectangle { width: 11; height: 11; radius: 6; color: lane.modelData.color }
                                Label { Layout.fillWidth: true; text: lane.modelData.label; font.pixelSize: 18; font.weight: Font.DemiBold; color: theme.textPrimary }
                                Label { text: String(lane.entries.length); color: theme.textSecondary }
                            }
                            Rectangle {
                                visible: lane.modelData.key === "doing" && executionService.active
                                Layout.fillWidth: true
                                implicitHeight: activeRun.implicitHeight + 22
                                radius: 12; color: theme.panelMuted
                                ColumnLayout {
                                    id: activeRun
                                    anchors.fill: parent; anchors.margins: 11
                                    Label { text: "Active run"; color: theme.textPrimary; font.bold: true }
                                    ProgressBar { Layout.fillWidth: true; from: 0; to: 100; value: executionService.progress }
                                    EllaButton { tokens: theme; text: "View run"; labelColor: theme.accent; onClicked: runDialog.open() }
                                }
                            }
                            Repeater {
                                model: lane.entries
                                delegate: Rectangle {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    implicitHeight: cardRow.implicitHeight + 22
                                    radius: 12; color: theme.panelMuted
                                    RowLayout {
                                        id: cardRow
                                        anchors.fill: parent; anchors.margins: 11
                                        Label { Layout.fillWidth: true; text: modelData.title+"\n"+["","High","Normal","Low"][modelData.priority]+(modelData.deadline?" · "+modelData.deadline:"")+(modelData.dependency?" · Dependency":"")+(modelData.parent?" · Subtask":""); textFormat: Text.PlainText; wrapMode: Text.Wrap; font.pixelSize: 16; color: theme.textPrimary }
                                        EllaButton {
                                            id: taskOptions
                                            tokens: theme; text: "..."; Accessible.name: "Task options"
                                            fillColor: "transparent"; borderLine: "transparent"
                                            onClicked: taskMenu.open()
                                            Menu {
                                                id: taskMenu
                                                y: taskOptions.height
                                                MenuItem {
                                                    text: "Review LocalForge draft…"
                                                    enabled: !executionService.simulationMode && executionService.available && !executionService.active && modelData.status!=="done" && personalWorkspace.current.id!=="personal" && !personalWorkspace.current.forge_id
                                                    onTriggered: manager.reviewTask(modelData)
                                                }
                                                MenuItem { text: "Edit and view history"; onTriggered: manager.editTask(modelData) }
                                                MenuItem { text: "Move to To do"; onTriggered: root.moveTask(modelData.id, "todo") }
                                                MenuItem { text: "Move to In progress"; onTriggered: root.moveTask(modelData.id, "doing") }
                                                MenuItem { text: "Move to Done"; onTriggered: root.moveTask(modelData.id, "done") }
                                                MenuSeparator {}
                                                MenuItem { text: "Remove task"; onTriggered: root.removeTask(modelData.id) }
                                            }
                                        }
                                    }
                                }
                            }
                            EllaButton {
                                visible: lane.modelData.key === "todo"
                                tokens: theme; text: "+  Add task"; labelColor: theme.accent
                                fillColor: "transparent"; borderLine: "transparent"
                                onClicked: manager.editTask({})
                            }
                        }
                    }
                }
            }
        }
    }
    component BoardTab: EllaButton {
        id: tab
        required property bool selected
        tokens: theme
        font.pixelSize: 16
        labelColor: selected ? theme.accent : theme.textPrimary
        background: Rectangle {
            color: tab.hovered ? theme.panelMuted : "transparent"
            radius: 6; border.color: tab.activeFocus ? theme.accent : "transparent"
            Rectangle {
                anchors.bottom: parent.bottom; width: parent.width
                visible: tab.selected; height: 3; radius: 2; color: theme.accent
            }
        }
    }
    Dialog {
        id: runDialog
        title: "Run controls"
        onClosed: confirmation.checked = false
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(root.width - 40, 720)
        height: Math.min(root.height - 36, implicitHeight)
        standardButtons: Dialog.Close
        contentItem: ScrollView {
            id: runScroll
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                width: runScroll.availableWidth
                spacing: 14
                Label { text: executionService.simulationMode ? "SIMULATION MODE — no model calls, code execution, VM operations, or project changes" : "REAL LOCALFORGE MODE — execution can modify the configured project after confirmation"; color: executionService.simulationMode ? theme.accent : "#b45309"; font.bold: true; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                EllaPanel { tokens: theme; Layout.fillWidth: true; implicitHeight: form.implicitHeight + 40
                    ColumnLayout { id: form; anchors.fill: parent; anchors.margins: 20; spacing: 14
                        Label { text: executionService.backendLabel + ": " + executionService.connectionState; color: executionService.available ? theme.accent : theme.textSecondary }
                        Label { visible: !executionService.simulationMode; text: executionService.projectSnapshot.projectId ? ("Project " + executionService.projectSnapshot.projectId + " · " + executionService.projectSnapshot.status + " · version " + executionService.projectSnapshot.version) : "Refresh project status before authorizing execution."; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: theme.textPrimary }
                        readonly property var snapshot: executionService.projectSnapshot
                        readonly property string draft: {
                            if (root.initialDraft.objective) return root.initialDraft.objective
                            if (!snapshot.objectiveDigest || !correctProject || !personalWorkspace.current.forge_id)
                                return ""
                            // Show only locally available text that hashes to the selected
                            // objective. The engine never sends the original private brief.
                            for (const item of root.boardTasks) {
                                const objective = item.title + (item.criteria ? "\n\nAcceptance criteria\n" + item.criteria : "")
                                if (executionService.matchesObjective(objective)) return objective
                            }
                            const objective = personalWorkspace.current.objective || ""
                            return executionService.matchesObjective(objective) ? objective : ""
                        }
                        onDraftChanged: { if (confirmation) confirmation.checked = false }
                        readonly property bool matches: !draft || Boolean(snapshot.objectiveDigest && executionService.matchesObjective(draft))
                        readonly property bool correctProject: !personalWorkspace.current.forge_id || personalWorkspace.current.forge_id.toLowerCase() === String(snapshot.projectId || "").toLowerCase()
                        Label { visible: !executionService.simulationMode && !form.correctProject; Layout.fillWidth: true; text: "The workspace is linked to another LocalForge project. Select its UUID in Settings first."; color: theme.warningText; wrapMode: Text.Wrap }
                        readonly property bool mayApprove: correctProject && matches && Boolean(snapshot.runAllowed || snapshot.planAllowed || snapshot.recoverAllowed)
                        readonly property string action: snapshot.planAllowed ? "Plan" : snapshot.recoverAllowed ? "Recover and resume" : snapshot.status === "paused" ? "Resume" : "Run"
                        RowLayout {
                            visible: !executionService.simulationMode
                            EllaButton {
                                tokens: theme; text: executionService.available ? "Refresh project status" : "Reconnect"
                                enabled: !executionService.active
                                onClicked: executionService.available ? executionService.prepareRealRun() : executionService.reconnect()
                            }
                            EllaButton {
                                visible: Boolean(form.snapshot.observeAllowed)
                                tokens: theme; text: "Monitor existing operation"
                                onClicked: executionService.observe()
                            }
                        }
                        Label {
                            visible: !executionService.simulationMode
                            Layout.fillWidth: true; wrapMode: Text.Wrap; color: theme.warningText; textFormat: Text.PlainText
                            text: form.snapshot.planAllowed
                                ? "Planning uses the configured project's existing objective and model. Review the frozen plan separately before running it."
                                : "Execution uses the selected project's frozen plan. An assistant draft cannot change it."
                        }
                        Label {
                            visible: Boolean(form.draft) && !executionService.simulationMode
                            Layout.fillWidth: true; wrapMode: Text.Wrap; color: theme.textPrimary; textFormat: Text.PlainText
                            text: "Draft objective\n" + form.draft + (!form.snapshot.objectiveDigest ? "" : form.matches
                                ? "\nMatches the selected LocalForge objective." : "\nObjective mismatch. Select the corresponding project in Settings.")
                        }
                        Label {
                            visible: !form.draft && Boolean(form.snapshot.objectiveDigest) && !executionService.simulationMode
                            Layout.fillWidth: true; wrapMode: Text.Wrap; color: theme.warningText; textFormat: Text.PlainText
                            text: "No matching objective is available in this workspace. Check the original LocalForge brief before authorizing work."
                        }
                        TextArea {
                            id: task; visible: executionService.simulationMode; Layout.fillWidth: true
                            text: form.draft || "Prepare a deterministic project summary"
                            enabled: !executionService.active; wrapMode: TextEdit.Wrap; color: theme.textPrimary
                            background: Rectangle { color: theme.panelMuted; radius: 8; border.color: theme.border }
                        }
                        ComboBox { id: scenario; visible: executionService.simulationMode; model: ["success","failure","cancellation","timeout","malformed","disconnect"]; enabled: !executionService.active }
                        Label {
                            visible: !executionService.simulationMode && Boolean(executionService.reviewText)
                            text: (executionService.active ? "Submitted review" : "Project review") + "\n" + executionService.reviewText
                            textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; color: theme.textPrimary
                        }
                        Label {
                            visible: Boolean(form.snapshot.supervisorEnabled)
                            text: "External supervision is enabled for this project. Escalation can send project data and may incur costs."
                            font.bold: true; Layout.fillWidth: true; wrapMode: Text.Wrap; color: theme.warningText
                        }
                        CheckBox {
                            id: confirmation; visible: !executionService.simulationMode && form.mayApprove
                            enabled: !executionService.active; Layout.fillWidth: true
                            text: "Authorize “" + form.action + "” at version " + (form.snapshot.version ?? "—")
                            palette.text: theme.textPrimary
                        }
                        RowLayout {
                            EllaButton {
                                tokens: theme; text: executionService.simulationMode ? "Run simulation" : form.action + " project"
                                visible: executionService.simulationMode || form.mayApprove
                                tone: "primary"; enabled: executionService.available && !executionService.active && (executionService.simulationMode || confirmation.checked)
                                onClicked: {
                                    if (executionService.simulationMode) executionService.startSimulation(task.text, scenario.currentText)
                                    else executionService.submitReview(form.draft, confirmation.checked)
                                }
                            }
                            EllaButton { tokens: theme; text: "Pause"; visible: !executionService.simulationMode && executionService.active; enabled: executionService.taskState === "running"; onClicked: executionService.pause() }
                            EllaButton { tokens: theme; text: "Cancel"; visible: executionService.active; enabled: executionService.taskState === "running"; onClicked: executionService.cancel() }
                        }
                        ProgressBar { Layout.fillWidth: true; from: 0; to: 100; value: executionService.progress }
                        Label { text: executionService.taskState + " — " + executionService.statusMessage; textFormat: Text.PlainText; color: theme.textSecondary; Layout.fillWidth: true; wrapMode: Text.Wrap }
                        Label { visible: executionService.resultText !== ""; text: executionService.resultText; textFormat: Text.PlainText; color: theme.textPrimary; Layout.fillWidth: true; wrapMode: Text.Wrap }
                        Label {
                            visible: Boolean(executionService.telemetry)
                            text: executionService.telemetry; textFormat: Text.PlainText
                            Layout.fillWidth: true; wrapMode: Text.Wrap; color: theme.textSecondary
                        }
                        EllaButton {
                            id: historyButton; tokens: theme; checkable: true
                            visible: executionService.history.length > 0
                            text: checked ? "Hide desktop history" : "Desktop history"
                        }
                        Repeater {
                            model: historyButton.checked ? executionService.history : []
                            delegate: Label {
                                required property var modelData
                                Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: theme.textSecondary
                                text: modelData.time + " · " + modelData.action + " · " + modelData.state
                                    + (modelData.operation ? " · " + modelData.operation : "")
                            }
                        }
                        EllaButton {
                            id: reviewButton; tokens: theme; checkable: true
                            text: checked ? "Hide engineering review" : "Review code or FPGA report"
                        }
                        TextArea {
                            id: reportInput; visible: reviewButton.checked; Layout.fillWidth: true
                            Layout.preferredHeight: 110; wrapMode: TextEdit.Wrap; color: theme.textPrimary
                            placeholderText: "Paste source, a build log, timing or utilization report for local analysis"
                            background: Rectangle { color: theme.panelMuted; radius: 8; border.color: theme.border }
                            onTextChanged: reportOutput.text = ""
                        }
                        EllaButton {
                            tokens: theme; visible: reviewButton.checked; text: "Analyze locally"
                            onClicked: reportOutput.text = executionService.reviewEngineeringText(reportInput.text)
                        }
                        EllaButton {
                            tokens: theme; visible: reviewButton.checked && reportOutput.text.length > 0
                            text: "Prepare engineering report…"
                            onClicked: {
                                runDialog.close()
                                root.exportReport(personalWorkspace.current.name+" engineering review",reportOutput.text)
                            }
                        }
                        Label {
                            id: reportOutput; visible: reviewButton.checked && text.length > 0
                            Layout.fillWidth: true; wrapMode: Text.Wrap; color: theme.textPrimary; textFormat: Text.PlainText
                        }
                    }
                }
            }
        }
    }
}
