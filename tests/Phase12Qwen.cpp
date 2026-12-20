// Opt-in Phase 12. Never add to automatic tests. Use only with an approved local model.
#include "assistant/AssistantCoordinator.h"
#include "assistant/AssistantService.h"
#include "core/PersonalWorkspace.h"
#include "database/DatabaseManager.h"
#include <QGuiApplication>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QJsonDocument>
#include <QProcess>
#include <QSettings>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QTest>
#include <algorithm>
#include <cstdio>
#include <stdexcept>

void logEvent(const QVariantMap &fields) {
    const auto line = QJsonDocument::fromVariant(fields).toJson(QJsonDocument::Compact);
    std::puts(line.constData());
    std::fflush(stdout);
}

void require(bool ok, const QString &description) {
    if (!ok) throw std::runtime_error(description.toStdString());
}

#include "library/LibraryService.h"
#include "core/WorkspaceService.h"
#include "search/SemanticSearchService.h"
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQmlContext>
#include <QQuickWindow>
#include <QQuickItem>
#include <QJSValue>
#include "library/FileRepository.h"
#include "search/IndexingService.h"
#include "models/FileListModel.h"
#include "core/ProductivityService.h"
#include "core/ProductivityDocuments.h"
#include "sync/IntegrationService.h"
#include "execution/EngineeringReview.h"
#include <QCryptographicHash>
#include <QSqlQuery>
#include <QJsonObject>

#include <windows.h>
#include <tlhelp32.h>
#include <cstdlib>

// Only the crash child owns this anonymous job. Windows closes it on abrupt exit.
void containCrash() {
    auto job=CreateJobObjectW(nullptr,nullptr);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION info{};
    info.BasicLimitInformation.LimitFlags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    require(job && SetInformationJobObject(job,JobObjectExtendedLimitInformation,&info,sizeof(info))
            && AssignProcessToJobObject(job,GetCurrentProcess()),"Cannot contain disposable crash test");
}
bool interruptOwnedWorker(const QString &expected) {
    const auto snapshot=CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS,0);
    if(snapshot==INVALID_HANDLE_VALUE) return false;
    PROCESSENTRY32W row{};
    row.dwSize=sizeof(row);
    bool stopped=false;
    for(bool ok=Process32FirstW(snapshot,&row);ok;ok=Process32NextW(snapshot,&row)) {
        if(row.th32ParentProcessID!=GetCurrentProcessId() || QString::fromWCharArray(row.szExeFile)!="llama-server.exe") continue;
        const auto handle=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION|PROCESS_TERMINATE,FALSE,row.th32ProcessID);
        if(!handle) continue;
        wchar_t image[4096];
        DWORD count=4096;
        if(QueryFullProcessImageNameW(handle,0,image,&count) &&
           QFileInfo(QString::fromWCharArray(image))==QFileInfo(expected)) stopped=TerminateProcess(handle,42);
        CloseHandle(handle);
        if(stopped) break;
    }
    CloseHandle(snapshot);
    return stopped;
}
QByteArray readBytes(const QString &path) {
    QFile file(path);
    require(file.open(QIODevice::ReadOnly),"Cannot read validation input");
    return file.readAll();
}
void writeNew(const QString &path, const QByteArray &data) {
    QFile file(path);
    require(file.open(QIODevice::WriteOnly|QIODevice::NewOnly) && file.write(data)==data.size(),"Need new validation artifact");
}
QString sha(const QByteArray &data) {
    return QCryptographicHash::hash(data,QCryptographicHash::Sha256).toHex();
}
int runStage(const QString &stage, const QString &root) {
    const QDir dir(root);
    require(!root.isEmpty() && dir.exists(".local-qa") && dir.isAbsolute(), "Missing isolated profile");
    QStandardPaths::setTestModeEnabled(true);
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, root);
    QSettings::setPath(QSettings::IniFormat, QSettings::SystemScope, root);
    QCoreApplication::setOrganizationName("EllaLocalValidation");
    QCoreApplication::setApplicationName("ScenarioValidation");
    qputenv("ELLA_APP_DATA_DIR",root.toUtf8());
    qputenv("ELLA_ASSISTANT_MODE","managed");
    qputenv("ELLA_ASSISTANT_PYTHON",QDir(QCoreApplication::applicationDirPath())
              .absoluteFilePath("../engine/.venv/Scripts/python.exe").toUtf8());
    auto &db=DatabaseManager::instance();
    require(db.initialize(),db.lastError());
    if (stage=="prepare") return 0;

    if(stage=="crash") containCrash();
    PersonalWorkspace workspace;
    AssistantService service;
    AssistantCoordinator chat(&service);
    QObject::connect(&workspace,&PersonalWorkspace::projectChanged,&chat,&AssistantCoordinator::projectChanged);
    const auto config=service.configuration();
    require(config["mode"]=="managed" && config["model"]=="Qwen3.5-9B-Q4_K_M", "Expected managed Qwen");
    require(QTest::qWaitFor([&]{return service.available();},20000),service.statusMessage());
    logEvent({{"stage",stage},{"device",config["workerDevice"]},{"process",QCoreApplication::applicationPid()}});
    QSettings state;
    int misses=0;
    QElapsedTimer elapsed;
    elapsed.start();
    const QDir build(QCoreApplication::applicationDirPath());
    auto check=[&](const QString &name,bool ok) {
        logEvent({{"check",name},{"pass",ok},{"ms",elapsed.elapsed()}});
        if(!ok) ++misses;
    };
    auto prefs=chat.preferences();
    prefs["route"]="local";
    require(chat.savePreferences(prefs),"Set local route");
    FileRepository repo;
    IndexingService indexing;
    indexing.resume();
    auto index=[&](int id) {
        FileRecord record;
        require(repo.fileById(id,&record),"Find source");
        indexing.reindexFile(record,true);
        require(QTest::qWaitFor([&]{auto s=indexing.status();
            return !s["running"].toBool() && !s["queued"].toInt();},20000),"Index timeout");
        require(!indexing.status()["failed"].toInt(),"Index failed");
    };
    auto source=[&](QString name,QByteArray data) {
        const auto path=dir.filePath(name);
        writeNew(path,data);
        require(repo.addFile(path,{},{},{},{},{},{},{},{}),"Catalog source");
        const int id=repo.getFileDetailsByPath(path)["id"].toInt();
        index(id);
        logEvent({{"source",name},{"id",id},{"sha256",sha(data)}});
        return id;
    };
    auto ask=[&](QString label,QString prompt,QVariantList files=QVariantList()) {
        auto start=elapsed.elapsed();
        const bool sent=files.isEmpty()?chat.submit(prompt,"chat"):chat.askDocuments(prompt,files);
        require(sent, "Submission refused: "+chat.status());
        require(QTest::qWaitFor([&]{return !chat.active();},160000),"Turn timeout");
        const auto msg=chat.messages().last().toMap();
        const auto answer=msg["content"].toString().trimmed();
        logEvent({{"turn",label},{"id",msg["id"]},{"model",msg["model"]},{"route",msg["provider"]},
            {"external",msg["externalAttempt"]},{"status",msg["status"]},{"error",msg["errorCode"]},
            {"answer",answer},{"citations",msg["citations"]},{"ms",elapsed.elapsed()-start}});
        require(msg["status"]=="completed" && msg["provider"]=="local" && msg["model"]==config["model"] &&
                msg.contains("externalAttempt") && !msg["externalAttempt"].toBool() && !answer.isEmpty(),
                "Incomplete local turn: "+chat.status());
        QSet<int> cited;
        for(const auto &raw : msg.value("citations").toList()) cited.insert(raw.toMap()["fileId"].toInt());
        for(const auto &id : files) check(label+" cites "+id.toString(),cited.contains(id.toInt()));
        return answer;
    };
    auto produce=[&](QString name,QString body,bool keep=true) {
        QTemporaryDir exportFolder;
        require(exportFolder.isValid(),"Allocate export folder");
        const auto output=exportFolder.path();
        require(QDir().mkpath(output),"Create output folder");
        ProductivityService files;
        auto wait=[&] {require(QTest::qWaitFor([&]{return !files.busy();},10000),"File operation timeout");};
        files.chooseFolder(QUrl::fromLocalFile(output).toString());
        wait();
        const auto path=QDir(output).filePath(name);
        files.previewDocument(name,body);
        wait();
        require(!QFile::exists(path) && files.preview().size()==1, "Missing preview: "+files.status());
        files.apply();
        wait();
        require(QFile::exists(path),"Missing document: "+files.status());
        QString error;
        auto text=ProductivityDocuments::extract(path,&error);
        check("reopened "+name,error.isEmpty() && body.simplified()==text.simplified());
        const auto bytes=readBytes(path);
        logEvent({{"artifact",name},{"bytes",bytes.size()},{"sha256",sha(bytes)}});
        if(keep) writeNew(build.filePath(name),bytes);
    };
    auto plan=[&](QStringList steps) {
        require(workspace.savePlan("personal",steps),"Persist reviewed plan");
        QString previous;
        auto tasks=workspace.tasks();
        require(tasks.size()==steps.size(),"Plan size");
        for(const auto &step : steps) {
            auto found=std::find_if(tasks.cbegin(),tasks.cend(),[&](const QVariant &v) {
                return v.toMap()["title"]==step && v.toMap()["dependency"].toString()==previous;
            });
            require(found!=tasks.cend(),"Missing ordered task");
            previous=found->toMap()["id"].toString();
            logEvent({{"step",step},{"taskId",previous}});
        }
        check("prerequisite enforced",!workspace.moveTask(previous,"doing"));
    };
    if(stage=="days") {
        const auto code=readBytes(build.filePath("../engine/src/localforge/integration/assistant_arithmetic.py"));
        int id=source("assistant_arithmetic.txt",code.left(code.indexOf("_TOTAL =")));
        const QString objective="Add day and days support to the copied checked_subtraction time planner.";
        const auto findings=ask("units","Inspect _UNIT and _EXPRESSION. Which time units does the current regex permit? "
            "Does it support days? Recommend the smallest change for day and days. Cite the source.",{id});
        const auto conv=chat.currentConversationId();
        require(chat.submit(objective,"execution"),chat.status());
        const auto draft=chat.executionDrafts().first().toMap()["id"].toString();
        const auto handoff=chat.handoffExecutionDraft(draft);
        check("reviewed handoff",handoff["objective"]==objective && handoff["conversationId"]==conv
            && !handoff["messageId"].toString().isEmpty() && chat.handoffExecutionDraft(draft).isEmpty());
        logEvent({{"handoff",handoff}});
        const QStringList steps={"Inspect the accepted time units and baseline behavior","Extend the single unit pattern on a clean copy",
            "Independently verify day allocations, follow-ups, mixed units, hours and dates"};
        plan(steps);
        const auto patch=ask("candidate","For that change, give just the new Python _UNIT assignment. "
            "Preserve the existing order, raw double-quoted string and append days? at the end. No markdown or explanation.",{id});
        require(patch==R"python(_UNIT = r"hours?|minutes?|seconds?|days?")python","Candidate outside review scope");
        produce("p12-qwen-days.md","# P12-DAYS-01\n\n"+objective+"\n\n"+findings+"\n\nSource SHA-256 "+sha(code)+
            "\n\nReviewed steps\n\n- "+steps.join("\n- ")+"\n\nCandidate for isolated verification\n\n"+patch+
            "\n\nDraft "+draft+"\n\nMessage "+handoff["messageId"].toString());
        produce("p12-qwen-unit.txt",patch);

    } else if (stage=="research") {
        auto first=readBytes(build.filePath("../docs/supported-formats.md"));
        auto second=readBytes(build.filePath("../docs/optional-components.md"));
        const int formats=source("supported-formats.md",first);
        const int optional=source("optional-components.md",second);
        const auto answer=ask("research","Compare both sources. Write a short research summary of scanned PDF search versus "
            "text PDF search, and what optional OCR component installation requires. Does missing OCR disable the core? "
            "Mention any contradiction. Cite BOTH sources by excerpt ID in citations.",{formats,optional});
        const auto citations=chat.messages().last().toMap()["citations"].toList();
        check("summary coverage",answer.contains("OCR",Qt::CaseInsensitive) && answer.contains("text",Qt::CaseInsensitive)
            && answer.contains("core",Qt::CaseInsensitive) && answer.contains("scanned",Qt::CaseInsensitive));
        FileListModel model;
        LibraryService library;
        WorkspaceService ws;
        SemanticSearchService semantic;
        QQmlEngine qml;
        auto ctx=qml.rootContext();
        ctx->setContextProperty("fileListModel",&model);
        ctx->setContextProperty("libraryService",&library);
        ctx->setContextProperty("workspaceService",&ws);
        ctx->setContextProperty("semanticSearchService",&semantic);
        QQmlComponent component(&qml,QUrl::fromLocalFile(build.absoluteFilePath("../src/ui/ReaderPage.qml")));
        require(component.isReady(),component.errorString());
        QStringList refs;
        for(const auto &raw : citations) {
            const auto citation=raw.toMap();
            const int id=citation["fileId"].toInt();
            const auto anchor=QJsonDocument::fromJson(citation["locatorJson"].toByteArray()).object().toVariantMap();
            const auto details=model.getDetailsById(id);
            require(details["id"].toInt()==id && (id==formats || id==optional),"Invalid Reader source");
            QQuickWindow window;
            window.resize(1380,960);
            QScopedPointer<QObject> obj(component.createWithInitialProperties({
                {"fileDetails",details},{"navigationStack",QVariantMap{}},{"initialAnchor",anchor}}));
            auto page=qobject_cast<QQuickItem*>(obj.data());
            require(page,component.errorString());
            page->setParentItem(window.contentItem());
            page->setSize(window.size());
            window.show();
            auto field=[&]() -> QObject * {
                auto v=page->property("textContentRef");
                return v.canConvert<QJSValue>() ? v.value<QJSValue>().toQObject() : v.value<QObject*>();
            };
            const auto ready=QTest::qWaitFor([&]{return field() && !field()->property("selectedText").toString().isEmpty();},5000);
            const auto selected=ready ? field()->property("selectedText").toString() : QString();
            const auto length=anchor["excerptLength"].toInt();
            const auto title=citation["title"].toString();
            // Qt Quick selectedText represents paragraph breaks as Unicode separators.
            const auto excerpt=selected.left(length).replace(QChar(0x2028),QChar(10)).replace(QChar(0x2029),QChar(10));
            check("Reader selection "+title,ready && selected.size()>=length && length>0
                && field()->property("selectionStart").toInt()==anchor["charStart"].toInt()
                && field()->property("selectionEnd").toInt()==anchor["charEnd"].toInt()
                && sha(excerpt.toUtf8())==citation["excerptSha256"]);
            logEvent({{"reader",title},{"selected",selected.size()},{"anchor",anchor},{"excerpt",excerpt.left(250)}});
            refs << title+" ("+anchor["locator"].toString()+")";
        }
        const auto setup=ask("setup check","Based only on Optional components, how must OCR installation be initiated, "
            "and how do I select a locally installed executable in Settings? Name the control and cite the source.",{optional});
        check("explicit OCR selection",setup.contains("Choose local tool",Qt::CaseInsensitive) && setup.contains("executable",Qt::CaseInsensitive));
        produce("p12-qwen-research-checked.md",answer+"\n\n"+setup+"\n\nSources\n\n"+refs.join("\n"));
        for(const auto &name : {"supported-formats.md","optional-components.md"}) {
            QFile file(dir.filePath(name));
            require(file.open(QIODevice::WriteOnly|QIODevice::Truncate) && file.write("Changed copy for stale citation test.")>0,"Update copy");
        }
        index(formats);
        index(optional);
        const auto before=chat.messages().size();
        const bool refused=!chat.submit("Where does it say that?","library");
        logEvent({{"stale",chat.status()}});
        check("changed text blocked",refused && chat.status().contains("changed") && !chat.active() && chat.messages().size()==before);
    } else if (stage=="client") {
        IntegrationService integrations;
        const QByteArray brief="Fictional client Orion wants a CSV validator in Python with a test suite and a README. "
            "Fixed budget USD 480. Delivery in 5 business days after receiving sample files. No deployment. "
            "No sample CSV has arrived yet. Ask for a sample before starting.";
        int id=source("Orion-brief.txt",brief);
        const auto proposal=ask("proposal","Analyze the client brief. Draft an accurate short proposal covering "
            "all deliverables, cost, schedule trigger, exclusion and next step. No additional promises.",{id});
        const auto sequence=ask("tasks","Give exactly four short imperative tasks, one per line, no numbering. "
            "Start with requesting a sample. Separate implementation, tests and README handoff.",{id});
        const auto reply=ask("reply","Write only a two-sentence client reply in English asking for the sample, "
            "confirming price and turnaround from receipt. Do not send.",{id});
        auto has=[](const QString &s,QStringList terms) {
            return std::all_of(terms.cbegin(),terms.cend(),[&](const QString &term){return s.contains(term,Qt::CaseInsensitive);});
        };
        check("proposal coverage",has(proposal,{"480","business days","sample","CSV","Python","test","README","deploy"}));
        check("unsent reply coverage",has(reply,{"480","business days","sample"}));
        auto steps=sequence.split('\n',Qt::SkipEmptyParts);
        check("task order",steps.size()==4 && has(steps.first(),{"sample"}) && has(steps[1],{"validat"})
              && has(steps[2],{"test"}) && has(steps.last(),{"README"}));
        if(steps.size()==4) plan(steps);
        auto draft=integrations.saveDraft({},"Reply",reply);
        require(!draft.isEmpty(),integrations.status());
        state.setValue("reply/id",draft);
        state.setValue("reply/hash",sha(reply.toUtf8()));
        check("one local draft and no account request",integrations.drafts().size()==1 && integrations.preview().isEmpty()
            && !integrations.busy() && integrations.results().isEmpty());
        produce("p12-qwen-proposal.docx",proposal);
    } else if (stage=="client-restart") {
        IntegrationService integrations;
        auto reply=integrations.loadDraft(state.value("reply/id").toString());
        check("one unchanged unsent reply after restart",!reply.isEmpty() && sha(reply.toUtf8())==state.value("reply/hash")
            && integrations.drafts().size()==1 && !integrations.busy() && integrations.preview().isEmpty());
        check("four saved tasks after restart",workspace.tasks().size()==4 && chat.messages().size()==6);
    } else if (stage=="daily") {
        const auto planText=ask("daily plan","Today is Sunday December 20 2026. Calibrate probes overdue December 18. "
            "Verify timing due today only after calibration. Draft notes in progress. High priority undated spare cable check. "
            "Package report due December 23. Renew permit due December 27. Archive data due December 28. "
            "Give a short prioritized daily plan, then list only upcoming deadlines for December 21 to 27 inclusive.");
        check("calibration before timing",planText.indexOf("calibr",0,Qt::CaseInsensitive)>=0 &&
            planText.indexOf("calibr",0,Qt::CaseInsensitive)<planText.indexOf("timing",0,Qt::CaseInsensitive));
        const auto summary=ask("progress","The overdue calibration is complete. Timing verification is now in progress. "
            "A repeat calibration was added, due December 25. Which tasks are in progress, what is the completed fraction of all "
            "tasks including the new one, and what are the next three dates? Keep it short.");
        check("summary recognizes recurrence",summary.contains("25") && summary.contains("23") && summary.contains("27")
            && (summary.contains("1/8") || summary.contains("1 of 8") || summary.contains("1 out of 8")));
    } else if (stage=="grounded") {
        auto add=[&](QString title,QString deadline={},int recurrence=0,QString dependency={}) -> QString {
            require(workspace.saveTask({{"title",title},{"deadline",deadline},{"priority",2},{"recurrence",recurrence},
                                         {"dependency",dependency}}),workspace.error());
            for(const auto &v: workspace.tasks()) if(v.toMap()["title"]==title) return v.toMap()["id"].toString();
            throw std::runtime_error("Task not found");
        };
        const auto probes=add("Calibrate probes","2026-12-18",7);
        const auto timing=add("Verify timing","2026-12-20",0,probes);
        const auto notes=add("Draft notes");
        add("Package report","2026-12-23");
        add("Renew permit","2026-12-27");
        add("Archive data","2026-12-28");
        add("Check spare cable");
        require(workspace.moveTask(notes,"doing") && workspace.moveTask(probes,"done")
            && workspace.moveTask(timing,"doing") && workspace.tasks().size()==8,"Reconstruct task history");
        QString records="Status,Task,Due date\n";
        for(const auto &entry:workspace.tasks()) {
            const auto t=entry.toMap();
            records+=t["status"].toString()+","+t["title"].toString()+","+t["deadline"].toString()+"\n";
        }
        records+="\n"+workspace.report();
        logEvent({{"taskLedger",records}});
        int file=source("Juniper-tasks.txt",records.toUtf8());
        const auto summary=ask("grounded progress","Today is 2026-12-20. From this task register give completed fraction "
            "as done/total, list both tasks marked doing and the next three deadlines strictly after today in order. "
            "Count recurring instances separately. Cite the register.",{file});
        const auto lower=summary.toLower();
        check("reconciles current task list",(lower.contains("1/8") || lower.contains("1 of 8") || lower.contains("1 out of 8"))
            && lower.contains("timing") && lower.contains("notes") && lower.contains("23") && lower.contains("25") && lower.contains("27"));
    } else if (stage=="fpga" || stage=="labeled" || stage=="review") {
        // Approved project snapshot. Copy only relevant, small text files into the disposable profile.
        const QDir project(qEnvironmentVariable("P12_FPGA_ROOT"));
        require(project.isAbsolute() && project.exists("zcu102_nm_bringup.xpr"),"Select the approved ZCU102 project");
        auto copy=[&](QString rel) {
            auto path=project.filePath(rel);
            auto info=QFileInfo(path);
            require(info.isFile() && !info.isSymLink() && info.size()<=262144,"Missing or oversized project input: "+info.fileName());
            const auto target=dir.filePath(info.fileName());
            require(QFile::copy(path,target),"Copy FPGA input");
            const auto data=readBytes(target);
            require(data==readBytes(path),"Copy hash mismatch");
            logEvent({{"input",info.suffix()},{"bytes",data.size()},{"sha256",sha(data)}});
            return QString::fromUtf8(data);
        };
        const auto xpr=copy("zcu102_nm_bringup.xpr");
        const auto rtl=copy("../fft_bram_radix2/fft_bram_radix2.srcs/sources_1/new/fft_top_runtime.sv");
        const auto xdc=copy("zcu102_nm_bringup.srcs/sources_1/bd/ofdm_zynqmp_dma_bd/ip/"
            "ofdm_zynqmp_dma_bd_zynq_ultra_ps_e_0_0/ofdm_zynqmp_dma_bd_zynq_ultra_ps_e_0_0.xdc");
        const auto synth=copy("zcu102_nm_bringup.runs/synth_1/ofdm_zynqmp_dma_bd_wrapper_utilization_synth.rpt");
        const auto timing=copy("export/zcu102_nm_bringup_timing_summary_impl.rpt");
        const auto util=copy("export/zcu102_nm_bringup_utilization_impl.rpt");
        const auto timingReview=EngineeringReview::inspect(timing);
        const auto utilization=EngineeringReview::inspect(util);
        const auto synthReview=EngineeringReview::inspect(synth);
        check("top module recognized",xpr.contains("fft_top_runtime.sv") && EngineeringReview::inspect(rtl).contains("Verilog/SystemVerilog"));
        check("clock constraint agrees",xdc.contains("create_clock -name clk_pl_0 -period \"10\"")
              && timing.simplified().contains("clk_pl_0 {0.000 5.000} 10.000 100.000"));
        check("timing adapter",timingReview.contains("Setup timing") && timingReview.simplified().contains("4.701 0.000 0 31072 0.012 0.000")
            && timing.contains("All user specified timing constraints are met."));
        check("synthesis black boxes",synth.contains("10. Black Boxes") && synthReview.simplified().contains("CLB LUTs | 0 |"));
        check("implementation utilization adapter",utilization.simplified().contains("CLB LUTs | 7487 |")
            && utilization.simplified().contains("CLB Registers | 8829 |") && utilization.simplified().contains("Block RAM Tile | 12 |")
            && utilization.simplified().contains("DSPs | 6 |"));
        auto line=[](const QString &text,QString term) {
            for(const auto &s:text.split('\n')) if(s.contains(term)) return s.simplified();
            throw std::runtime_error(("Expected report row missing: "+term).toStdString());
        };
        QString clocks=line(xdc,"create_clock -name clk_pl_0")+"\n"+line(timing,"Waveform(ns)")+"\n"+line(timing,"clk_pl_0  {")+
            "\n"+line(timing,"WNS(ns)")+"\n"+line(timing,"4.701 " )+"\n"+line(timing,"All user specified timing constraints")+
            "\n"+line(timing,"register/latch pins with no clock.")+"\n"+line(timing,"pins that are not constrained for maximum delay.");
        QString resources="Implementation utilization\nSite Type | Used | Fixed | Available | Util%\n";
        for(auto key:{"| CLB LUTs","| CLB Registers","| Block RAM Tile","| DSPs"}) resources+=line(util,key)+"\n";
        resources+="Synthesis wrapper utilization\n"+line(synth,"| CLB LUTs")+"\n"+line(synth,"10. Black Boxes")
            +"\n"+line(synth,"| ofdm_zynqmp_dma_bd_axi_dma_0_0");
        logEvent({{"clockCheck",clocks},{"utilCheck",resources}});
        if(stage!="fpga") {
            const auto fields=line(timing,"4.701 ").split(' ');
            require(fields.size()==12,"Timing table width");
            QStringList labels={"WNS","TNS","setup failures","setup endpoints","WHS","THS","hold failures",
                "hold endpoints","WPWS","TPWS","pulse failures","pulse endpoints"};
            QStringList pairs;
            for(int i=0;i<fields.size();++i) pairs << labels[i]+" = "+fields[i];
            clocks.replace(line(timing,"4.701 "),pairs.join("\n"));
        }
        auto timeId=source("clock-and-timing.txt",clocks.toUtf8());
        auto areaId=source("utilization.txt",resources.toUtf8());
        auto report=ask("FPGA review","Write a compact engineering progress report for the two extracts. "
            "Quote clock period and MHz, WNS, TNS, WHS, constraints verdict and all four implementation used counts. "
            "Identify the smallest timing margin and one review action. Explain why synthesis wrapper LUT count is misleading. "
            "Cite both sources. Do not claim any tool was run."+QString(stage=="review"?
            " Start with an explicit line each for clock, WNS, TNS, WHS and WPWS with numerical values and units. "
            "Compare individual worst slacks separately from negative slack totals. Consider black boxes.":stage=="labeled"?
            " Compare individual WNS, WHS and WPWS margins separately from total negative slacks. Account for black boxes.":""),{timeId,areaId});
        for(auto key:{"4.701","0.000","0.012","100","10","7487","8829","12","6"})
            check("matches "+QString(key),report.simplified().remove(',').contains(key));
        check("flags black boxes",report.contains(QRegularExpression("black[ -]?box",QRegularExpression::CaseInsensitiveOption)));
        produce(stage=="review"?"p12-qwen-fpga-review.md":stage=="fpga"?"p12-qwen-fpga.md":"p12-qwen-fpga-labeled.md",report+"\n\nReviewed extracts\n\n"+clocks+"\n\n"+resources);
    } else if(stage=="recovery") {
        auto answer=ask("baseline","Respond with just the word Juniper.");
        check("local baseline",answer.contains("Juniper",Qt::CaseInsensitive));
        state.setValue("baseline",sha(answer.toUtf8()));
        state.setValue("conversation",chat.currentConversationId());
        require(chat.submit("Write a detailed 500-word explanation of steam engines.","chat"),chat.status());
        QTest::qWait(350);
        require(chat.active(),"Cancellation missed active turn");
        chat.cancel();
        require(QTest::qWaitFor([&]{return !chat.active();},20000),"Cancellation timeout");
        auto msg=chat.messages().last().toMap();
        logEvent({{"cancelStatus",msg["status"]},{"code",msg["errorCode"]}});
        check("cancel interrupted once",msg["status"]=="interrupted" && msg["errorCode"]=="cancelled" && chat.messages().size()==4);
        require(QTest::qWaitFor([&]{return service.available();},30000),"No provider after cancel");
        require(chat.submit("Describe four types of clouds in detail.","chat"),chat.status());
        QTest::qWait(350);
        require(chat.active() && interruptOwnedWorker(build.filePath("../tools/local-ai/b13171/llama-server.exe")),
            "Could not interrupt our own Qwen child");
        require(QTest::qWaitFor([&]{return !chat.active();},20000),"Disconnect timeout");
        msg=chat.messages().last().toMap();
        logEvent({{"providerStatus",msg["status"]},{"code",msg["errorCode"]}});
        check("worker loss marked failed",msg["status"]=="failed" && (msg["errorCode"]=="worker_disconnected"
              || msg["errorCode"]=="provider_failed"));
        // The HTTP failure and the worker exit notification can arrive in either order.
        logEvent({{"justAfterFailure",service.connectionState()}});
        QTest::qWait(2300);
        const auto recovered=QTest::qWaitFor([&]{return service.available();},5000);
        logEvent({{"settled",service.connectionState()},{"code",service.errorCode()},{"needManualReconnect",!recovered}});
        check("automatic reconnect without replay",recovered && chat.messages().size()==6 && !chat.active());
        if(!recovered) {
            service.reconnect();
            require(QTest::qWaitFor([&]{return service.available();},30000),"Reconnect failed");
        }
        auto result=ask("after worker loss","Reply with just the word Sparrow.");
        check("new turn after failure",result.contains("Sparrow",Qt::CaseInsensitive) && chat.messages().size()==8);
    } else if(stage=="crash") {
        require(chat.currentConversationId()==state.value("conversation") && chat.messages().size()==8,"Pre-crash continuity");
        QObject::connect(&service,&AssistantService::answerChanged,&chat,[&]{
            if(!chat.active() || service.answerText().size()<128) return;
            // Delay processing the remaining chunks so the coordinator's own checkpoint timer can fire.
            QTest::qWait(375);
            const auto saved=chat.messages().last().toMap();
            const auto content=saved["content"].toString();
            logEvent({{"checkpoint",saved["status"]},{"chars",content.size()},{"ms",elapsed.elapsed()}});
            if(saved["status"]!="streaming" || content.isEmpty()) std::_Exit(9);
            state.setValue("partial",sha(content.toUtf8()));
            state.setValue("interruptedId",saved["id"]);
            state.sync();
            std::_Exit(42);
        });
        require(chat.submit("Write an informative 180-word guide to the water cycle, in full sentences.","chat"),chat.status());
        require(QTest::qWaitFor([&]{return !chat.active();},120000),"Crash checkpoint timeout");
        throw std::runtime_error("Did not reach crash checkpoint");
    } else if(stage=="reopen" || stage=="reopen-again") {
        const auto messages=chat.messages();
        require(messages.size()==10 && chat.currentConversationId()==state.value("conversation"),"Lost or duplicated turn");
        auto last=messages.last().toMap();
        check("preserved interrupted answer",last["status"]=="interrupted" && last["errorCode"]=="app_restart"
            && last["id"]==state.value("interruptedId") && sha(last["content"].toString().toUtf8())==state.value("partial"));
        check("prior outcomes retained",sha(messages[1].toMap()["content"].toString().toUtf8())==state.value("baseline")
            && messages[3].toMap()["errorCode"]=="cancelled" && messages[5].toMap()["status"]=="failed"
            && messages[7].toMap()["status"]=="completed");
        int recovered=0;
        for(const auto &raw : chat.activity()) if(raw.toMap()["kind"]=="turn_recovered") ++recovered;
        check("one recovery, no replay",recovered==1 && !chat.active() && chat.conversations().size()==1);
        if(stage=="reopen-again") {
            const auto next=ask("after two starts","Reply only with the word Maple.");
            check("new turn after crash",next.contains("Maple",Qt::CaseInsensitive) && chat.messages().size()==12);
        }
    } else throw std::runtime_error("Unknown validation stage");
    return misses?2:0;
}

int main(int argc,char **argv) {
    QGuiApplication app(argc,argv);
    const auto args=app.arguments();
    if (args.size()<2 || args[1]!="--live-local-qwen") return 64;
    try {
        if (args.size()==5 && args[2]=="--child") return runStage(args[3],args[4]);
        require(args.size()==3,"Specify an individual validation scenario");
        QTemporaryDir profile;
        require(profile.isValid(),"Could not allocate disposable profile");
        QFile marker(profile.filePath(".local-qa"));
        require(marker.open(QIODevice::NewOnly|QIODevice::WriteOnly),"Profile marker");
        marker.close();
        int result=0;
        QStringList stages={"prepare",args[2]};
        if (args[2]=="client") stages << "client-restart";
        if (args[2]=="recovery") stages << "crash" << "reopen" << "reopen-again";
        for (const auto &stage : stages) {
            QProcess child;
            child.setProcessChannelMode(QProcess::ForwardedChannels);
            auto env=QProcessEnvironment::systemEnvironment();
            for (const auto &key : env.keys()) {
                const auto name=key.toUpper();
                if (name.startsWith("ELLA_") || name.startsWith("LLAMA_") || name.startsWith("CODEX_")
                    || name.startsWith("OPENAI_")) env.remove(key);
            }
            child.setProcessEnvironment(env);
            child.start(app.applicationFilePath(),{"--live-local-qwen","--child",stage,profile.path()});
            require(child.waitForStarted() && child.waitForFinished(-1) && child.exitStatus()==QProcess::NormalExit,
                    "Validation subprocess failed");
            if(stage=="crash") {require(child.exitCode()==42,"Expected crash checkpoint"); continue;}
            if (child.exitCode()==2) result=2;
            else if (child.exitCode()!=0) return child.exitCode();
            if (QString(stage)=="prepare")
                require(QFile::copy(profile.filePath("ella.db"),profile.filePath("baseline.db")),"Backup empty library");
        }
        return result;
    } catch (const std::exception &error) {
        logEvent({{"failure",QString::fromUtf8(error.what())}});
        return 1;
    }
}
