// Standalone opt-in driver. Build via Phase12Execution.py with the existing
// Debug ellaCore library. No product APIs or CTest defaults are changed.
#include "core/PersonalWorkspace.h"
#include "database/DatabaseManager.h"
#include "execution/ExecutionService.h"
#include <QCoreApplication>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QJsonDocument>
#include <QRegularExpression>
#include <QSettings>
#include <QStandardPaths>
#include <QThread>
#include <cstdio>
#include <stdexcept>

static void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

template<typename F> static void until(F predicate, const char* message, int milliseconds=12000) {
    QElapsedTimer timer;
    timer.start();
    while (!predicate()) {
        check(timer.elapsed() < milliseconds, message);
        QCoreApplication::processEvents(QEventLoop::AllEvents, 25);
        QThread::msleep(10);
    }
}

int main(int argc, char** argv) {
    QCoreApplication app(argc,argv);
    QVariantMap log;
    QElapsedTimer timer;
    timer.start();
    try {
        const auto args=app.arguments();
        check(args.size()==3 && qEnvironmentVariable("ELLA_PHASE12_COPY")=="P12-DAYS-01", "wrong invocation");
        const auto action=args[2];
        log["action"]=action;
        const QDir base(app.applicationDirPath());
        check(base.dirName()=="p12-execution" && QRegularExpression("^[a-f0-9]{6}/[prc]$").match(args[1]).hasMatch(), "unexpected root");
        const QDir dir(base.filePath(args[1]));
        check(dir.canonicalPath()==dir.absolutePath() && QFileInfo(dir.filePath("r/.git/HEAD")).isFile(), "isolated repository required");
        check(!QFileInfo(dir.filePath("assets/build")).exists(), "expected empty isolated assets");
        const auto profile=dir.filePath("qt");
        check(QDir().mkpath(profile),"profile directory");
        QStandardPaths::setTestModeEnabled(true);
        app.setOrganizationName("EllaTests");
        app.setApplicationName("Days01");
        QSettings::setDefaultFormat(QSettings::IniFormat);
        QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,profile);
        QSettings::setPath(QSettings::IniFormat,QSettings::SystemScope,profile);
        qputenv("ELLA_APP_DATA_DIR",profile.toUtf8());
        qputenv("ELLA_ENGINE_MODE","real");
        qputenv("ELLA_LOCALFORGE_STATE_ROOT",dir.filePath("s").toUtf8());
        qputenv("ELLA_LOCALFORGE_ASSETS_ROOT",dir.filePath("assets").toUtf8());
        check(DatabaseManager::instance().initialize(),"isolated profile initialization");
        PersonalWorkspace workspace;
        ExecutionService service;
        until([&]{return service.available();},"authenticated hello unavailable");
        check(!service.simulationMode(),"simulation forbidden");
        const QString title="Add day and days support to the copied checked_subtraction time planner.";
        const QString criteria="10 days minus 2 days for design and 3 days for review leaves 5 days. A follow-up setting design to 1 day leaves 6. Reject mixed hours and days. Preserve existing hours and date handling.";
        const QString objective=title+"\n\nAcceptance criteria\n"+criteria;
        if(action=="import") {
            check(workspace.saveProject({{"name","P12-DAYS-01"},{"directory",dir.filePath("r")},{"objective",title}}),"project");
            for(const auto& data:workspace.projects())
                if (data.toMap().value("name")=="P12-DAYS-01")
                    check(workspace.selectProject(data.toMap().value("id").toString()),"select");
            check(workspace.saveTask({{"title",title},{"criteria",criteria}}),"task");
            check(workspace.tasks().size()==1,"single task");
            const auto task=workspace.tasks().first().toMap();
            const auto taskId=task.value("id").toString();
            log["taskId"]=taskId;
            log["localProjectId"]=workspace.current().value("id");
            auto review=[&]() {
                service.reviewTaskImport(taskId);
                until([&]{return service.draftImport().value("state")!="reviewing";},"review deadline");
                const auto info=service.draftImport();
                check(info.value("state")=="ready" && info.value("objective")==objective &&
                      info.value("repository")==dir.filePath("r") && info.value("stateRoot")==dir.filePath("s"),"review mismatch");
                return info.value("reviewId").toString();
            };
            const auto stale=review();
            check(workspace.saveTask({{"id",taskId},{"title","Changed after review"},{"criteria",criteria}}),"edit task");
            service.confirmTaskImport(stale,true);
            check(service.draftImport().value("state")=="failed","stale task authorized");
            log["staleTaskRejected"]=true;
            check(workspace.saveTask({{"id",taskId},{"title",title},{"criteria",criteria}}),"restore task");
            const auto denied=review();
            service.confirmTaskImport(denied,false);
            check(service.draftImport().value("state")=="failed" && workspace.current().value("forge_id").toString().isEmpty(),
                  "unconfirmed task authorized");
            log["declinedImportDenied"]=true;
            const auto id=review();
            log["approvedImport"]=service.draftImport();
            service.confirmTaskImport(id,true);
            until([&]{return service.draftImport().value("state")!="saving";},"draft deadline",35000);
            check(service.draftImport().value("state")=="saved" && workspace.current().value("forge_id")==id,"draft not linked");
            service.discoverProjects();
            until([&]{return !service.projects().isEmpty();},"discovery");
            check(service.projects().size()==1 && service.selectProject(id),"selection");
            until([&]{return service.available();},"reconnect");
            log["events"]=workspace.history(taskId);
        }
        const auto id=workspace.current().value("forge_id").toString();
        check(!id.isEmpty() && service.configuration().value("projectId")==id && workspace.tasks().size()==1,
              "wrong project or lost task after reopen");
        check(service.projectSnapshot().isEmpty(),"stale approval persisted");
        service.submitReview(objective,true);
        check(!service.active() && service.taskState()=="failed","run accepted before fresh snapshot");
        log["denial"]=service.statusMessage();
        log["noStoredApproval"]=true;
        log["projectId"]=id;
        log["historyBefore"]=service.history();
        service.prepareRealRun();
        until([&]{return !service.projectSnapshot().isEmpty();},"snapshot");
        const auto snapshot=service.projectSnapshot();
        check(service.matchesObjective(objective) && snapshot.value("projectId")==id &&
              !snapshot.value("supervisorEnabled").toBool(),"objective or supervision mismatch");
        log["snapshot"]=snapshot;
        log["review"]=service.reviewText();
        if(action=="import" || action=="inspect") {
            check(!service.active(),"inspect started work");
        } else {
            if(action=="observe" || action=="pause" || action=="cancel") {
                check(snapshot.value("observeAllowed").toBool(),"no active operation");
                service.observe();
            } else {
                const QString permission=(action=="plan" ? "planAllowed" : action=="recover" ? "recoverAllowed" : "runAllowed");
                check(QStringList({"plan","run","detach","recover"}).contains(action) && snapshot.value(permission).toBool(),
                      "operation unavailable");
                if(action!="plan") {
                    check(service.reviewText().contains("assistant_arithmetic.py") && service.reviewText().contains("pytest") &&
                          service.reviewText().contains("compileall") && snapshot.value("tasks").toMap().value("total").toInt()==1,
                          "wrong execution plan");
                }
                service.submitReview("unrelated",true);
                check(!service.active(),"unrelated task permitted");
                service.submitReview(objective,false);
                check(!service.active(),"missing consent permitted");
                log["mismatchAndMissingConsentRejected"]=true;
                service.submitReview(objective,true);
            }
            check(service.active(),"operation not started");
            until([&]{return !service.history().isEmpty() &&
                !service.history().first().toMap().value("operation").toString().isEmpty();},"operation receipt");
            if (action=="pause") service.pause();
            if (action=="cancel") service.cancel();
            if(action!="detach") until([&]{return !service.active();},"terminal deadline",55000);
        }
        log["historyAfter"]=service.history();
        log["telemetry"]=service.telemetry();
        log["result"]=service.resultText();
        log["state"]=action=="import" ? "linked" : action=="inspect" ? "inspected" : service.taskState();
        log["progress"]=service.progress();
    } catch(const std::exception& e) { log["error"]=QString::fromUtf8(e.what()); }
    log["elapsedMs"]=timer.elapsed();
    const auto data=QJsonDocument::fromVariant(log).toJson(QJsonDocument::Compact);
    std::fwrite(data.constData(),1,data.size(),stdout);
    return log.contains("error") ? 1 : 0;
}
