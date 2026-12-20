// Opt-in Phase 12 scenario 6. Never register with CTest. No providers or accounts.
#include "core/PersonalWorkspace.h"
#include "core/ProductivityService.h"
#include "database/DatabaseManager.h"
#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QJsonDocument>
#include <QProcess>
#include <QSettings>
#include <QSqlQuery>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QTest>
#include <QUrl>
#include <QUuid>
#include <cstdio>
#include <stdexcept>

namespace {
void logRow(const QVariantMap& row) {
    std::puts(QJsonDocument::fromVariant(row).toJson(QJsonDocument::Compact).constData());
    std::fflush(stdout);
}
void require(bool ok, const QString& item) {
    if (!ok) throw std::runtime_error(item.toStdString());
}
void check(bool ok, const QString& item) {
    logRow({{"check",item},{"pass",ok}});
    require(ok,item);
}
QVariantMap lookup(const QVariantList& list,const QString& key,const QString& value) {
    for (const auto& raw : list)
        if (raw.toMap().value(key).toString()==value) return raw.toMap();
    return {};
}
QString digest(const QByteArray& bytes) {
    return QString::fromLatin1(QCryptographicHash::hash(bytes,QCryptographicHash::Sha256).toHex());
}
QByteArray read(const QString& path) {
    QFile input(path);
    require(input.open(QFile::ReadOnly),"Expected local file unavailable");
    return input.readAll();
}

void stage(const QString& name, const QDir& root, const QString& token) {
    require(root.isAbsolute() && !token.isEmpty() && read(root.filePath(".phase12-qa"))==token.toUtf8(),
            "Refusing an unmarked profile");
    QStandardPaths::setTestModeEnabled(true);
    QCoreApplication::setOrganizationName("EllaLocalValidation");
    QCoreApplication::setApplicationName("Phase12Productivity");
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, root.path());
    QSettings::setPath(QSettings::IniFormat, QSettings::SystemScope, root.path());
    qputenv("ELLA_APP_DATA_DIR",root.filePath("profile").toUtf8());
    auto& database = DatabaseManager::instance();
    require(database.initialize(),database.lastError());
    QSettings state(root.filePath("validation.ini"),QSettings::IniFormat);
    const QDate today=QDate::currentDate();
    auto date=[today](int days){ return today.addDays(days).toString(Qt::ISODate); };
    logRow({{"launch",name},{"pid",QCoreApplication::applicationPid()},
            {"localTime",QDateTime::currentDateTime().toString(Qt::ISODateWithMs)}});
    if (name=="empty") {
        state.setValue("today",date(0));
        state.sync();
        return;
    }
    require(state.value("today").toString()==date(0),"Date changed during run. Repeat away from midnight.");
    PersonalWorkspace w;
    auto note=[&](const QString& source){return lookup(w.notices(),"source",source);};
    auto job=[&](const QString& kind){return lookup(w.routines(),"kind",kind);};
    auto task=[&](const QString& id){return lookup(w.tasks(),"id",id);};
    const QString filename="Juniper progress.md";
    const QString reportPath=root.filePath("reports/"+filename);
    if (name=="enter") {
        check(w.tasks().isEmpty() && w.routines().isEmpty() && w.notices().isEmpty(),"Fresh profile");
        require(w.saveProject({{"name","Juniper review"},{"objective","Check the lab handoff"}}),w.error());
        const auto project=lookup(w.projects(),"name","Juniper review")["id"].toString();
        require(!project.isEmpty() && w.selectProject(project),"Select test project");
        state.setValue("project",project);
        auto add=[&](QString title,int offset,int priority,bool remind=false,int interval=0,QString dependency={}) {
            QVariantMap data{{"title",title},{"priority",priority},{"dependency",dependency},
                             {"recurrence",interval},{"remind",remind},{"criteria","Reviewed and logged"}};
            if (offset!=999) data["deadline"]=date(offset);
            require(w.saveTask(data),w.error());
            const auto id=lookup(w.tasks(),"title",title)["id"].toString();
            require(!id.isEmpty(),"Missing saved task");
            return id;
        };
        const auto earlier=add("Calibrate probes",-2,1,true,7);
        const auto due=add("Verify timing",0,2,true,0,earlier);
        state.setValue("calibration",earlier);
        state.setValue("timing",due);
        const auto notes=add("Draft notes",999,3);
        require(w.moveTask(notes,"doing"),w.error());
        add("Package report",3,2,true);
        add("Renew permit",7,2);
        add("Archive data",8,3);
        add("Check spare cable",999,1);
        check(w.tasks().size()==7 && !w.moveTask(due,"doing") && !w.moveTask(due,"done") &&
              task(due)["status"]=="todo" && w.history(due).size()==1,"Prerequisite enforced without partial updates");
        check(!w.schedule("Send email",date(0),1,1),"External routine inadmissible");
        require(w.schedule("Daily plan",date(-4),1,3,"00:00"),w.error());
        require(w.schedule("Deadline watch",date(0),1,1,"00:00"),w.error());
        check(w.notices().isEmpty() && w.routines().size()==2,"Routine cursors saved for next launch");
        state.sync();
        return;
    }
    const auto calibration=state.value("calibration").toString(), timing=state.value("timing").toString();
    check(w.current()["id"]==state.value("project"),"Active project restored on "+name);
    if (name=="catch-up") {
        const auto plan=note("Daily plan"), watch=note("Deadline watch");
        const auto daily=plan["body"].toString(), deadlines=watch["body"].toString();
        logRow({{"plan",daily},{"deadlineWatch",deadlines},{"notices",w.notices().size()}});
        check(w.tasks().size()==7 && w.notices().size()==4 && note(calibration)["due"]==date(-2) &&
              note(timing)["due"]==date(0),"Startup issued overdue and current reminders only");
        check(plan["due"]==date(0)+"T00:00" && job("Daily plan")["remaining"].toInt()==2 &&
              job("Daily plan")["due"]==date(1) && job("Deadline watch")["remaining"].toInt()==0,
              "Five eligible daily slots coalesced to one and one execution consumed");
        check(daily.count("• ")==4 && daily.contains("Calibrate probes · todo · overdue "+date(-2)) &&
              daily.contains("Verify timing · waiting on Calibrate probes · "+date(0)) &&
              daily.contains("Draft notes · doing") && daily.contains("Check spare cable") &&
              !daily.contains("Package report"),"Daily plan reflects actual priority, dependency and dates");
        check(deadlines.count("• ")==4 && deadlines.contains("Calibrate probes") && deadlines.contains("Verify timing") &&
              deadlines.contains("Package report · todo · "+date(3)) && deadlines.contains("Renew permit · todo · "+date(7)) &&
              !deadlines.contains("Archive data"),"Deadline watch includes day seven and excludes day eight");
        require(w.dismiss(plan["id"].toInt()) && w.dismiss(note(calibration)["id"].toInt()),"Mark two items read");
        require(w.schedule("Daily plan",date(1),1,0,"00:00"),"Cancel routine");
        require(w.moveTask(calibration,"done") && w.moveTask(timing,"doing"),"Complete prerequisite and begin timing");
        const auto successor=lookup(w.tasks(),"deadline",date(5));
        state.setValue("successor",successor.value("id"));
        check(w.tasks().size()==8 && successor["title"]=="Calibrate probes" && successor["status"]=="todo" &&
              successor["recurrence"].toInt()==7 && successor["remind"].toBool() &&
              successor["criteria"]=="Reviewed and logged" && task(calibration)["recurrence"].toInt()==0 &&
              !w.moveTask(calibration,"done"),"One weekly successor created on original cadence");
        require(w.record("Milestone","Probe calibration accepted"),w.error());
        require(w.schedule("Project status",date(0),1,1,"00:00"),"Arm local status timer");
        QElapsedTimer timer;
        timer.start();
        // Wait for the real 60-second timer, without invoking checkDue or advancing time.
        const bool delivered=QTest::qWaitFor([&]{return !note("Project status").isEmpty();},85000);
        logRow({{"actualSchedulerWaitMs",timer.elapsed()}});
        check(delivered && w.notices().size()==5 && job("Project status")["remaining"].toInt()==0,
              "Production timer delivered the status exactly once");
        const auto report=w.report();
        logRow({{"report",report}});
        check(report==note("Project status")["body"] && report.contains("1 of 8 tasks complete") &&
              report.contains("Calibrate probes · todo · "+date(5)) && report.contains("Verify timing · doing") &&
              !report.contains("waiting on") && report.contains("Probe calibration accepted") &&
              report.contains("Routine cancelled · Daily plan") && report.count("• ")==7,
              "Progress report reconciles completion, remaining tasks, audit and next occurrence");
        require(root.mkdir("reports"),"Create local output folder");
        ProductivityService files;
        auto wait=[&]{require(QTest::qWaitFor([&]{return !files.busy();},10000),"Productivity operation timed out");};
        files.chooseFolder(root.filePath("profile")); wait();
        check(files.folder().isEmpty() && files.preview().isEmpty(),"File service excludes protected app profile");
        files.chooseFolder(root.filePath("reports")); wait();
        require(!files.folder().isEmpty(),files.status());
        files.previewDocument(filename,report); wait();
        check(files.preview().size()==1 && !QFile::exists(reportPath),"Report preview does not write");
        files.apply(); wait();
        const auto bytes=read(reportPath);
        check(bytes==report.toUtf8(),"Generated Markdown matches displayed report byte for byte");
        state.setValue("digest",digest(bytes));
        logRow({{"reportSha256",digest(bytes)},{"bytes",bytes.size()}});
        state.sync();
        return;
    }
    const auto successor=state.value("successor").toString();
    check(w.tasks().size()==8 && task(calibration)["status"]=="done" && task(timing)["status"]=="doing" &&
          task(successor)["deadline"]==date(5) && w.history(successor).size()==1 &&
          w.history(calibration).size()==2 && w.history(timing).size()==2,"Task states and recurrence history survive "+name);
    check(note("Daily plan")["seen"].toBool() && note(calibration)["seen"].toBool() &&
          !note(timing)["seen"].toBool() && !note("Deadline watch")["seen"].toBool(),
          "Read and unread flags both persist on "+name);
    check(digest(read(reportPath))==state.value("digest") && read(reportPath)==w.report().toUtf8(),
          "Saved report and live summary agree on "+name);
    for (const auto& row : w.routines()) require(row.toMap()["remaining"].toInt()==0,"Routine was reactivated");
    if (name=="resume") {
        check(w.routines().size()==3 && w.notices().size()==5,"Restart did not duplicate reminders or restore cancelled schedules");
        require(w.selectProject("personal"),"Switch scope");
        check(w.notices().isEmpty() && w.tasks().isEmpty() && !w.report().contains("Juniper"),"Personal scope contains no project data");
        require(w.selectProject(state.value("project").toString()),"Restore scope");
        // Supplement real-time launches with a date argument, never changing the system clock.
        check(w.checkDue(today.addDays(5),QTime(12,0)) && w.checkDue(today.addDays(5),QTime(12,0)) &&
              w.notices().size()==7 && note(successor)["due"]==date(5) &&
              note(lookup(w.tasks(),"title","Package report")["id"].toString())["due"]==date(3) &&
              note("Daily plan")["due"]==date(0)+"T00:00",
              "Injected day five issues two new reminders once and respects cancellation");
    } else if (name=="confirm") {
        check(w.notices().size()==7 && note(successor)["due"]==date(5) && w.routines().size()==3 &&
              note("Daily plan")["due"]==date(0)+"T00:00","Final restart preserved reminders without duplicate jobs");
        QSqlQuery query(database.database());
        check(query.exec("PRAGMA integrity_check") && query.next() && query.value(0)=="ok" &&
              query.exec("PRAGMA foreign_key_check") && !query.next(),"SQLite integrity and foreign keys");
    } else throw std::runtime_error("Unknown stage");
}
}

int main(int argc,char** argv) {
    QCoreApplication app(argc,argv);
    const auto args=app.arguments();
    if (args.size()<2 || args[1]!="--validate-local-productivity") return 64;
    try {
        if (args.size()==5) { stage(args[2],QDir(args[3]),args[4]); return 0; }
        require(args.size()==2,"Unexpected arguments");
        QTemporaryDir profile;
        require(profile.isValid(),"Create temporary profile");
        const auto token=QUuid::createUuid().toString(QUuid::Id128);
        QFile marker(profile.filePath(".phase12-qa"));
        require(marker.open(QIODevice::NewOnly|QIODevice::WriteOnly) && marker.write(token.toUtf8())==token.size(),
                "Write disposable profile marker");
        marker.close();
        QElapsedTimer total;
        total.start();
        for (const auto& name : QStringList{"empty","enter","catch-up","resume","confirm"}) {
            auto env=QProcessEnvironment::systemEnvironment();
            for (const auto& key : env.keys()) {
                if (key.startsWith("ELLA_") || key.startsWith("OPENAI_") ||
                    key.startsWith("LLAMA_") || key.startsWith("CODEX_")) env.remove(key);
            }
            QProcess child;
            child.setProcessEnvironment(env);
            child.setProcessChannelMode(QProcess::ForwardedChannels);
            QElapsedTimer elapsed;
            elapsed.start();
            child.start(app.applicationFilePath(),{"--validate-local-productivity",name,profile.path(),token});
            require(child.waitForStarted() && child.waitForFinished(120000) && child.exitStatus()==QProcess::NormalExit,
                    "Productivity stage did not exit normally");
            logRow({{"stage",name},{"elapsedMs",elapsed.elapsed()},{"exit",child.exitCode()}});
            require(child.exitCode()==0,"Failed stage "+name);
            if (name=="empty")
                require(QFile::copy(profile.filePath("profile/ella.db"),profile.filePath("baseline.db")),"Copy empty database");
        }
        check(profile.remove(),"Disposable profile and report removed");
        logRow({{"elapsedMs",total.elapsed()},{"result","passed"},{"qt",qVersion()}});
        return 0;
    } catch(const std::exception& error) {
        logRow({{"failure",QString::fromUtf8(error.what())}});
        return 1;
    }
}
