// Opt-in disposable profile seeder. Run via Phase12Restore.py, never via CTest.
#include "core/AppConfig.h"
#include "core/WorkspaceService.h"
#include "database/DatabaseManager.h"
#include "notes/NoteManager.h"
#include <QDir>
#include <QFile>
#include <QGuiApplication>
#include <QSettings>
#include <QSignalSpy>
#include <QSqlQuery>
#include <QStandardPaths>
#include <QTest>
#include <QUrl>
#include <cstdio>
#include <stdexcept>

namespace {
void require(bool condition, const char* label) {
    if (!condition) throw std::runtime_error(label);
}

void seed() {
    const auto root = qEnvironmentVariable("ELLA_APP_DATA_DIR");
    const auto parent = QDir(QCoreApplication::applicationDirPath()).canonicalPath();
    const QFileInfo profile(root);
    require(!root.isEmpty() && profile.isDir() && !profile.isSymLink() && !profile.isJunction()
            && !parent.isEmpty() && profile.dir().canonicalPath() == parent
            && profile.fileName().startsWith("p12-restore-") && !QFile::exists(root + "/ella.db")
            && QDir(root).entryList(QDir::AllEntries | QDir::NoDotAndDotDot | QDir::Hidden).isEmpty(),
            "Fresh isolated profile required");
    QStandardPaths::setTestModeEnabled(true);
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,root);
    QSettings::setPath(QSettings::IniFormat,QSettings::SystemScope,root);
    require(QDir(AppConfig::appDataDirectory()).canonicalPath() == profile.canonicalFilePath(),
            "Profile guard failed");
    auto& manager = DatabaseManager::instance();
    require(manager.initialize(), "Create library");
    NoteManager notes;
    int first = 0;
    for (int i = 0; i < 96; ++i) {
        const auto note = notes.createNote(QString("Synthetic %1").arg(i), {}, {}, {}, {},
            QString("<p>Archive revision %1</p>").arg(i));
        const int id = note["id"].toInt();
        require(id > 0,"Create note");
        if (!i) first = id;
    }
    QSqlQuery q(manager.database());
    for (const auto& sql : {
            "INSERT INTO assistant_conversations(id,title,created_at,updated_at) VALUES('c','Archive','now','now')",
            "INSERT INTO assistant_messages(id,conversation_id,sequence,role,status,content,created_at) "
            "VALUES('u','c',0,'user','completed','Fixture question','now'),('a','c',1,'assistant','completed','Archive answer','now')",
            "INSERT INTO assistant_memories(id,memory_text,created_at,updated_at) VALUES('m','Archive memory','now','now')",
            "INSERT INTO personal_tasks(id,project_id,title,status) VALUES('t','personal','Archive task','todo')",
            "INSERT INTO task_events(task_id,event) VALUES('t','created')",
            "INSERT INTO notices(project_id,source,due,body,seen) VALUES('personal','test','2026-12-20','Fixture',1)"
        }) require(q.exec(sql),"Seed durable records");

    WorkspaceService service;
    QSignalSpy completed(&service,&WorkspaceService::operationFinished);
    auto done = [&](bool restore) {
        require(QTest::qWaitFor([&]{return completed.size()==1;},30000),"Workspace operation timed out");
        const auto result = completed.takeFirst().first().toMap();
        require(result["ok"].toBool() && result["restartRequired"].toBool() == restore,
                restore ? "Stage restore" : "Create backup");
    };
    const auto archive = QUrl::fromLocalFile(root + "/personal.ella-backup").toString();
    require(service.backupLibrary(archive)["queued"].toBool(),"Queue backup");
    done(false);
    require(notes.saveNote(first,"Newer note", {}, {}, {}, {}, "<p>Original retained</p>"),"Edit original note");
    for (const auto& sql : {
            "UPDATE assistant_conversations SET title='Current' WHERE id='c'",
            "UPDATE assistant_messages SET content='Current answer' WHERE id='a'",
            "UPDATE assistant_memories SET memory_text='Current memory' WHERE id='m'",
            "UPDATE personal_tasks SET title='Current task',status='doing' WHERE id='t'",
            "INSERT INTO task_events(task_id,event) VALUES('t','started')"
        }) require(q.exec(sql),"Advance original records");
    require(service.restoreLibrary(archive)["queued"].toBool(),"Queue restore");
    done(true);
    require(service.restorePending(),"Restore must be pending");
}
}

int main(int argc, char** argv) {
    QGuiApplication app(argc, argv);
    if (app.arguments() != QStringList{app.arguments().first(),"--stage-disposable-restore"}) return 64;
    try {
        seed();
        return 0;
    } catch (const std::exception& error) {
        std::fprintf(stderr,"%s\n",error.what());
        return 1;
    }
}
