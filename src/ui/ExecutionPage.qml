import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    required property bool darkMode
    property var initialDraft: ({})
    EllaTokens { id: theme; darkMode: parent.darkMode }
    Component.onCompleted: if (!executionService.simulationMode && executionService.available) executionService.prepareRealRun()
    Connections {
        target: executionService
        function onProjectSnapshotChanged() { confirmation.checked = false }
        function onConnectionStateChanged() { if (!executionService.simulationMode && executionService.available) executionService.prepareRealRun() }
    }
    ScrollView { anchors.fill: parent; contentWidth: availableWidth
        ColumnLayout { width: parent.width; spacing: 18; anchors.margins: 28
            Label { text: "Execution lab"; color: theme.textPrimary; font.pixelSize: 30; font.bold: true }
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
