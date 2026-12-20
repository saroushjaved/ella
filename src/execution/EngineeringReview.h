#pragma once

#include <QRegularExpression>
#include <QStringList>

// Read-only adapters operate on supplied text. A report can provide diagnostic
// hints, but can never authorize tools, paths, or a successful verification.
namespace EngineeringReview {
inline QString inspect(const QString& input) {
    if (input.isEmpty() || input.size() > 262144)
        return "Paste between 1 and 262,144 characters.";
    struct Adapter { QString name; QRegularExpression pattern; };
    static const Adapter adapters[] = {
        {"C/C++", QRegularExpression(R"(^\s*(?:#\s*include\b|(?:class|struct|namespace)\s+\w+))")},
        {"Python", QRegularExpression(R"(^\s*(?:(?:async\s+)?def\s+\w+\s*\(|from\s+\S+\s+import\s+))")},
        {"Qt/QML", QRegularExpression(R"(^\s*(?:import\s+Qt\w+|Q_OBJECT\b|Q_PROPERTY\s*\())")},
        {"CMake", QRegularExpression(R"(^\s*(?:cmake_minimum_required|find_package|add_executable|add_library|target_link_libraries)\s*\()", QRegularExpression::CaseInsensitiveOption)},
        {"MATLAB", QRegularExpression(R"(^\s*function\s+(?:\[[^\]]+\]\s*=\s*|\w+\s*=\s*)?\w+\s*\()")},
        {"Verilog/SystemVerilog", QRegularExpression(R"(^\s*(?:module|interface|always_ff|always_comb|endmodule)\b)")},
        {"VHDL", QRegularExpression(R"(^\s*(?:entity\s+\w+\s+is|architecture\s+\w+\s+of\b|library\s+ieee\b))",QRegularExpression::CaseInsensitiveOption)},
        {"Vivado", QRegularExpression(R"(\b(?:Vivado|synth_design|route_design|place_design|write_bitstream)\b)",QRegularExpression::CaseInsensitiveOption)},
        {"Vitis", QRegularExpression(R"(\b(?:Vitis|v\+\+|vitis_hls|csynth_design|vitis-run|xil_printf)(?:\s|\(|$))",QRegularExpression::CaseInsensitiveOption)}
    };
    static const QRegularExpression diagnostic(R"(\b(?:critical warning|error|fatal|warning|failed|violated)\b)",QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression slack(R"(\b(?:WNS|TNS|WHS|THS|Slack)(?:\s*\([^)]*\))?\s*[:=]\s*([-+]?\d+(?:\.\d+)?))",QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression timing(R"(^\s*(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+\d+\s+\d+)");
    static const QRegularExpression resource(R"(^\s*\|\s*(?:Slice LUTs|CLB LUTs|Slice Registers|CLB Registers|Block RAM Tile|DSPs?|DSP48\w*|LUT|BRAM|FF)\b)",QRegularExpression::CaseInsensitiveOption);
    QStringList findings;
    int count=0, warningCount=0, timingHeader=-100;
    const auto lines=input.split('\n');
    for (int index=0; index<lines.size(); ++index) {
        const auto& line=lines[index];
        if (line.size()>4096) { ++count; if (findings.size()<40) findings << QString("L%1 · line exceeds review limit").arg(index+1); continue; }
        auto add=[&](const QString& category) {
            ++count;
            if (findings.size()<40) findings << QString("L%1 · %2 · ").arg(index+1).arg(category) + line.trimmed().left(180);
        };
        if (line.contains("WNS(ns)") && line.contains("TNS(ns)")) timingHeader=index;
        const auto pair=timing.match(line);
        if (pair.hasMatch() && index-timingHeader<=5) {
            const auto wns=pair.captured(1).toDouble(), tns=pair.captured(2).toDouble();
            add(wns<0||tns<0 ? "Negative setup slack" : "Setup timing");
            timingHeader=-100;
        } else if (slack.match(line).hasMatch()) {
            add(slack.match(line).captured(1).toDouble()<0 ? "Negative slack" : "Timing");
        } else if (resource.match(line).hasMatch()) {
            add("Utilization");
        } else if (diagnostic.match(line).hasMatch()) {
            ++warningCount;
            add("Review diagnostic");
        } else {
            for (const auto& adapter:adapters)
                if (adapter.pattern.match(line).hasMatch()) { add(adapter.name); break; }
        }
    }
    if (!count) return "No recognized structures or report entries. No tools ran.";
    findings.prepend(QString("Showing %1 of %2 entries · %3 diagnostic lines · no tools ran")
                     .arg(findings.size()).arg(count).arg(warningCount));
    return findings.join('\n');
}
} // namespace EngineeringReview
