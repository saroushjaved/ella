import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore

Item {
    id: root
    required property bool darkMode
    property var initialDraft: ({})
    EllaTokens { id: theme; darkMode: root.darkMode }
    Settings {
        id: boardSettings
        location: workspaceBoardSettingsUrl
        category: "WorkspaceBoard"
        property string tasksJson: "[]"
    }
    readonly property var boardTasks: {
        try { return JSON.parse(boardSettings.tasksJson) } catch (error) { return [] }
    }
    property bool boardView: true
    readonly property var lanes: [
        {key:"todo", label:"To do", color:"#aa6b97"},
        {key:"doing", label:"In progress", color:"#ffa879"},
        {key:"done", label:"Done", color:"#66c7ba"}
    ]

    function laneTasks(lane) { return boardTasks.filter(item => item.status === lane) }
    function addTask(title) {
        const taskTitle = title.trim()
        if (taskTitle) boardSettings.tasksJson = JSON.stringify(boardTasks.concat([{id: Date.now().toString(), title: taskTitle, status:"todo"}]))
    }
    function moveTask(id, status) {
        boardSettings.tasksJson = JSON.stringify(boardTasks.map(item => item.id === id ? {id:item.id, title:item.title, status:status} : item))
    }
    function removeTask(id) {
        boardSettings.tasksJson = JSON.stringify(boardTasks.filter(item => item.id !== id))
    }
    Component.onCompleted: {
        if (!executionService.simulationMode && executionService.available) executionService.prepareRealRun()
        if (initialDraft.id) runDialog.open()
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
                EllaButton { tokens: theme; text: "+  New task"; tone: "primary"; radiusValue: 22; onClicked: { taskName.clear(); newTask.open() } }
            }
            RowLayout {
                Layout.fillWidth: true
                Label { Layout.fillWidth: true; text: executionService.projectSnapshot.projectId || "Personal workspace"; color: theme.textPrimary; font.pixelSize: 18; elide: Text.ElideRight }
                EllaButton { tokens: theme; text: executionService.active ? "View active run" : "Run controls"; onClicked: runDialog.open() }
            }
            RowLayout {
                BoardTab { text: "Board"; selected: root.boardView; onClicked: root.boardView = true }
                BoardTab { text: "List"; selected: !root.boardView; onClicked: root.boardView = false }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: theme.border }
            GridLayout {
                Layout.fillWidth: true
                columns: root.boardView ? 3 : 1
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
                                        Label { Layout.fillWidth: true; text: modelData.title; textFormat: Text.PlainText; wrapMode: Text.Wrap; font.pixelSize: 16; color: theme.textPrimary }
                                        EllaButton {
                                            id: taskOptions
                                            tokens: theme; text: "..."; Accessible.name: "Task options"
                                            fillColor: "transparent"; borderLine: "transparent"
                                            onClicked: taskMenu.open()
                                            Menu {
                                                id: taskMenu
                                                y: taskOptions.height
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
                                onClicked: { taskName.clear(); newTask.open() }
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
        id: newTask
        title: "New task"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(root.width - 40, 430)
        standardButtons: Dialog.Ok | Dialog.Cancel
        onOpened: taskName.forceActiveFocus()
        onAccepted: root.addTask(taskName.text)
        contentItem: EllaTextField {
            id: taskName
            tokens: theme
            placeholderText: "Task name"
            onAccepted: if (text.trim()) newTask.accept()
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
                        EllaButton { visible: !executionService.simulationMode; tokens: theme; text: "Refresh project status"; enabled: executionService.available && !executionService.active; onClicked: executionService.prepareRealRun() }
                        Label { visible: Boolean(root.initialDraft.id); Layout.fillWidth: true; text: "Assistant draft loaded for review. This did not authorize or start execution; refresh the project snapshot and confirm below."; color: theme.warningText; wrapMode: Text.WordWrap; font.bold: true }
                        TextArea { id: task; Layout.fillWidth: true; placeholderText: executionService.simulationMode ? "Describe a simulated task…" : "Describe this authorized run for your local record…"; text: root.initialDraft.objective || (executionService.simulationMode ? "Prepare a deterministic project summary" : "Run the selected LocalForge project"); enabled: !executionService.active; wrapMode: TextEdit.Wrap; color: theme.textPrimary; background: Rectangle { color: theme.panelMuted; radius: 8; border.color: theme.border } }
                        ComboBox { id: scenario; visible: executionService.simulationMode; model: ["success","failure","cancellation","timeout","malformed","disconnect"]; enabled: !executionService.active }
                        CheckBox { id: confirmation; visible: !executionService.simulationMode; enabled: !executionService.active && Boolean(executionService.projectSnapshot.runAllowed); text: executionService.projectSnapshot.projectId ? ("I authorize project " + executionService.projectSnapshot.projectId + " at version " + executionService.projectSnapshot.version) : "Refresh status to enable authorization"; palette.text: theme.textPrimary }
                        RowLayout {
                            EllaButton { tokens: theme; text: executionService.simulationMode ? "Run simulation" : "Run LocalForge project"; tone: "primary"; enabled: executionService.available && !executionService.active && (executionService.simulationMode || (confirmation.checked && Boolean(executionService.projectSnapshot.runAllowed))); onClicked: executionService.startTask(task.text, executionService.simulationMode ? scenario.currentText : "success", executionService.simulationMode || confirmation.checked) }
                            EllaButton { tokens: theme; text: "Cancel"; enabled: executionService.active; onClicked: executionService.cancel() }
                        }
                        ProgressBar { Layout.fillWidth: true; from: 0; to: 100; value: executionService.progress }
                        Label { text: executionService.taskState + " — " + executionService.statusMessage; color: theme.textSecondary; Layout.fillWidth: true; wrapMode: Text.WordWrap }
                        Label { visible: executionService.resultText !== ""; text: executionService.resultText; color: theme.textPrimary; Layout.fillWidth: true; wrapMode: Text.WordWrap }
                    }
                }
            }
        }
    }
}
