#include <QtTest>
#include <QSettings>
#include <QSqlQuery>
#include "core/PersonalWorkspace.h"
#include "database/DatabaseManager.h"

class PersonalWorkspaceTests : public QObject {
    Q_OBJECT
    QTemporaryDir root;
private slots:
    void initTestCase() {
        QVERIFY(root.isValid());
        qputenv("ELLA_APP_DATA_DIR",root.path().toUtf8());
        QSettings legacy(root.filePath("workspace-board.ini"),QSettings::IniFormat);
        legacy.setValue("WorkspaceBoard/tasksJson",R"([{"title":"Earlier","status":"doing"}])");
        legacy.sync();
        QVERIFY2(DatabaseManager::instance().initialize(),qPrintable(DatabaseManager::instance().lastError()));
    }
    void importRestartAndArchive() {
        PersonalWorkspace w;
        QCOMPARE(w.tasks().size(),1);
        QCOMPARE(w.tasks().first().toMap()["title"].toString(),"Earlier");
        QVERIFY(w.saveProject({{"name","Atlas"},{"directory",root.path()},{"objective","Isolate"}}));
        QVERIFY(!w.saveProject({{"name","Atlas"}}));
        const auto id=w.projects().last().toMap()["id"].toString();
        QVERIFY(w.selectProject(id));
        QVERIFY(w.tasks().isEmpty());
        QVERIFY(w.record("Decision","Use FPGA"));
        PersonalWorkspace restart;
        QCOMPARE(restart.current()["id"].toString(),id);
        QVERIFY(restart.report().contains("Use FPGA"));
        QVERIFY(restart.selectProject("personal"));
        QCOMPARE(restart.tasks().size(),1);
        QVERIFY(restart.archive(id,true));
        QVERIFY(!restart.selectProject(id));
        QVERIFY(restart.archive(id,false));
        QVERIFY(!restart.report().contains("FPGA"));
    }
    void dependenciesAndReminders() {
        PersonalWorkspace w;
        const auto id=w.tasks().first().toMap()["id"].toString();
        QVERIFY(w.saveTask({{"title","Prerequisite"},{"parent",id},{"deadline","2020-01-01"},{"remind",true},{"recurrence",7}}));
        const auto child=w.tasks().first().toMap()["id"].toString();
        QVERIFY(!w.moveTask(id,"done"));
        QVERIFY(!w.saveTask({{"id",child},{"title","Cycle"},{"parent",id},{"dependency",id}}));
        QVERIFY(!w.moveTask(id,"remove"));
        QVERIFY(w.checkDue());
        QVERIFY(w.checkDue());
        QCOMPARE(w.notices().size(),1);
        QVERIFY(w.moveTask(child,"done"));
        QVERIFY(w.moveTask(id,"done"));
        QVERIFY(!w.moveTask(child,"todo"));
        QCOMPARE(w.tasks().size(),3);
        QCOMPARE(w.history(child).size(),2);
        QVERIFY(!w.saveTask({{"title","Broken date"},{"deadline","2023-02-29"}}));
    }
    void atomicWorkflow() {
        PersonalWorkspace w;
        const auto before=w.tasks().size();
        QVERIFY(!w.savePlan("personal",{"step one"," "}));
        QVERIFY(!w.savePlan("wrong-scope",{"step one","step two"}));
        QCOMPARE(w.tasks().size(),before);
        QVERIFY(w.savePlan("personal",{"step one","step two"}));
        QCOMPARE(w.tasks().size(),before+2);
        QString first,second;
        for (const auto &raw:w.tasks()) {
            const auto item=raw.toMap();
            if (item["title"]=="step one") first=item["id"].toString();
            if (item["title"]=="step two") second=item["id"].toString();
        }
        QVERIFY(!w.moveTask(second,"doing"));
        QVERIFY(w.moveTask(first,"done"));
        QVERIFY(w.moveTask(second,"doing"));
    }
    void localClockAndMissedSlots() {
        PersonalWorkspace w;
        const auto date=QDate(2032,1,1);
        QVERIFY(!w.schedule("End of day","2032-01-01",1,3,"27:30"));
        QVERIFY(w.schedule("End of day","2032-01-01",1,3,"18:00"));
        QVERIFY(w.checkDue(date,QTime(17,59)));
        QCOMPARE(w.routines().first().toMap()["remaining"].toInt(),3);
        QVERIFY(w.checkDue(date,QTime(18,0)));
        QCOMPARE(w.routines().first().toMap()["remaining"].toInt(),2);
        QVERIFY(w.checkDue(date.addDays(10),QTime(10,0)));
        QCOMPARE(w.routines().first().toMap()["remaining"].toInt(),1);
        QVERIFY(w.checkDue(date.addDays(10),QTime(18,0)));
        QCOMPARE(w.routines().first().toMap()["remaining"].toInt(),0);
    }
    void routineReportsAndArtifacts() {
        PersonalWorkspace w;
        QVERIFY(w.saveProject({{"name","Report fixture"}}));
        const auto id=w.projects().last().toMap()["id"].toString();
        QVERIFY(w.selectProject(id));
        QVERIFY(w.record("Artifact","synthesis.txt"));
        QVERIFY(w.saveTask({{"title","Release"},{"priority",1}}));
        QVERIFY(w.saveTask({{"title","Review"},{"deadline","2030-01-01"}}));
        QVERIFY(w.saveTask({{"title","Later"},{"deadline","2030-03-01"}}));
        for (const auto &kind: {"Morning briefing","Daily plan","Weekly review","Deadline watch",
                                "Project status","Research monitoring","Commitments","End of day"})
            QVERIFY(w.schedule(kind,"2030-01-02",1,1));
        QVERIFY(w.checkDue(QDate(2030,1,2),QTime(9,0)));
        QCOMPARE(w.notices().size(),8);
        for (const auto &raw:w.notices()) {
            const auto note=raw.toMap();
            const auto body=note["body"].toString();
            QVERIFY(!body.contains("Earlier"));
            if (note["source"]=="Daily plan") {
                QVERIFY(body.contains("Release"));
                QVERIFY(body.contains("overdue 2030-01-01"));
                QVERIFY(!body.contains("Later"));
            }
            if (note["source"]=="Deadline watch") {
                QVERIFY(body.contains("Review"));
                QVERIFY(!body.contains("Release") && !body.contains("Later"));
            }
            if (note["source"]=="Project status") QVERIFY(body.contains("synthesis.txt"));
            QVERIFY(w.dismiss(note["id"].toInt()));
        }
        PersonalWorkspace restart;
        for (const auto &raw:restart.notices()) QVERIFY(raw.toMap()["seen"].toBool());
        QVERIFY(restart.selectProject("personal"));
        QVERIFY(!restart.report().contains("synthesis.txt"));
    }
    void noExternalOrDuplicateJobs() {
        PersonalWorkspace w;
        QVERIFY(!w.schedule("send","2020-01-01",1,1));
        QVERIFY(w.schedule("Daily plan","2020-01-01",1,2));
        const auto date=QDate::currentDate();
        QVERIFY(w.checkDue(date));
        QCOMPARE(w.routines().first().toMap()["remaining"].toInt(),1);
        const auto count=w.notices().size();
        PersonalWorkspace restart;
        QCOMPARE(restart.notices().size(),count);
        QVERIFY(restart.schedule("Daily plan","2020-01-01",1,0));
        QVERIFY(restart.checkDue(date.addDays(1)));
        QCOMPARE(restart.routines().first().toMap()["remaining"].toInt(),0);
    }
};
QTEST_GUILESS_MAIN(PersonalWorkspaceTests)
#include "PersonalWorkspaceTests.moc"
