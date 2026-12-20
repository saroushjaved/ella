#include <QtTest>
#include <QTemporaryDir>
#include <QSignalSpy>
#include <QSqlQuery>
#include <QFile>
#include <QProcess>
#include <QtCore/private/qzipwriter_p.h>
#include <QtCore/private/qzipreader_p.h>
#include "core/AppConfig.h"
#include "core/WorkspaceService.h"
#include "database/DatabaseManager.h"
#include "models/FileListModel.h"
#include "notes/NoteManager.h"
#include "search/ContentExtractor.h"

class WorkspaceTests: public QObject {
    Q_OBJECT
    QTemporaryDir data;
    QByteArray probe = qgetenv("ELLA_TEST_RESTORE_PROBE");
    static QByteArray contents(const QString& path) {
        QFile file(path);
        return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray();
    }
    void launchProbe(const QString& profile, const QString& phase) {
        QProcess child;
        auto environment = QProcessEnvironment::systemEnvironment();
        environment.insert("ELLA_TEST_RESTORE_PROBE", phase);
        environment.insert("ELLA_APP_DATA_DIR", profile);
        child.setProcessEnvironment(environment);
        const QString log = profile + "/probe.log";
        child.start(QCoreApplication::applicationFilePath(), {"restoreProbe", "-o", log + ",txt"});
        QVERIFY(child.waitForFinished(15000));
        QVERIFY2(child.exitStatus() == QProcess::NormalExit && child.exitCode() == 0, contents(log).constData());
    }
private slots:
    void initTestCase() {
        QVERIFY(data.isValid());
        if (probe.isEmpty()) qputenv("ELLA_APP_DATA_DIR",data.path().toUtf8());
        else {
            QVERIFY(qEnvironmentVariableIsSet("ELLA_APP_DATA_DIR"));
            QVERIFY(QFileInfo(AppConfig::appDataDirectory()).fileName().startsWith("test-restore-"));
            QString warning;
            const bool opened = WorkspaceService::applyPendingRestore(&warning);
            if (probe == "failed") {
                QVERIFY(!opened);
                QVERIFY(warning.contains("preserved"));
            } else {
                QVERIFY2(opened, qPrintable(warning));
                QVERIFY(warning.isEmpty());
            }
        }
        QVERIFY(DatabaseManager::instance().initialize());
    }
    void cleanupTestCase() { DatabaseManager::instance().database().close(); }
    void restoreProbe() {
        if (probe.isEmpty()) return;
        WorkspaceService service;
        QVERIFY(!service.restorePending());
        NoteManager notes;
        if (probe == "stage") {
            const auto note = notes.createNote("Résumé", "", "", "", "", "<p>Backup body</p>");
            QVERIFY(!note.isEmpty());
            const auto path = QUrl::fromLocalFile(AppConfig::appDataDirectory() + "/my backup.ella-backup").toString();
            QSignalSpy done(&service, &WorkspaceService::operationFinished);
            QVERIFY(service.backupLibrary(path)["queued"].toBool());
            QTRY_COMPARE_WITH_TIMEOUT(done.size(), 1, 5000);
            QVERIFY2(done.takeFirst().first().toMap()["ok"].toBool(), qPrintable(service.status()));
            QVERIFY(notes.saveNote(note["id"].toInt(),"New", "", "", "", "", "<p>Original retained</p>"));
            QVERIFY(service.restoreLibrary(path)["queued"].toBool());
            QTRY_COMPARE_WITH_TIMEOUT(done.size(), 1, 5000);
            QVERIFY2(done.takeFirst().first().toMap()["ok"].toBool(), qPrintable(service.status()));
            QVERIFY(service.restorePending());
            return;
        }
        QSqlQuery query(DatabaseManager::instance().database());
        QVERIFY(query.exec("SELECT path FROM files WHERE extension='ellanote'"));
        QVERIFY(query.next());
        const auto path = query.value(0).toString();
        const bool restored = probe == "restored" || probe == "restage" || probe == "secondRestore";
        QCOMPARE(QFileInfo(path).fileName().startsWith("restored-"), restored);
        QVERIFY(contents(path).contains(restored ? "Backup body" : "Original retained"));
        QVERIFY(!query.next());
        const auto snapshots = QDir(AppConfig::appDataDirectory()).entryList({"ella.db.before-restore-*"}, QDir::Files);
        QCOMPARE(snapshots.size(), probe == "secondRestore" ? 2 : (restored ? 1 : 0));
        if (probe == "restage") {
            const auto archive = AppConfig::appDataDirectory() + "/from-restored.ella-backup";
            QSignalSpy done(&service,&WorkspaceService::operationFinished);
            QVERIFY(service.backupLibrary(archive)["queued"].toBool());
            QTRY_COMPARE_WITH_TIMEOUT(done.size(),1,5000);
            QVERIFY2(done.takeFirst().first().toMap()["ok"].toBool(),qPrintable(service.status()));
            QVERIFY(service.restoreLibrary(archive)["queued"].toBool());
            QTRY_COMPARE_WITH_TIMEOUT(done.size(),1,5000);
            QVERIFY2(done.takeFirst().first().toMap()["ok"].toBool(),qPrintable(service.status()));
            QVERIFY(service.restorePending());
        }
    }
    void restoreAcrossProcesses_data() {
        QTest::addColumn<QString>("scenario");
        for (const auto* scenario : {"normal","partialCopy","missingNote","tamperedDb","wrongNote","collision","cancel"})
            QTest::newRow(scenario) << QString(scenario);
    }
    void restoreAcrossProcesses() {
        QFETCH(QString, scenario);
        QTemporaryDir profile(data.filePath("test-restore-XXXXXX"));
        QVERIFY(profile.isValid());
        launchProbe(profile.path(), "stage");
        const auto pending = profile.filePath("pending-restore.json");
        const auto request = QJsonDocument::fromJson(contents(pending)).object();
        QVERIFY(!request.isEmpty());
        const auto stage = request["stage"].toString();
        const auto stagedNote = stage + "/notes/1.ellanote";
        const auto finalNote = profile.filePath("notes/restored-" + request["token"].toString() + "-1.ellanote");
        const bool restore = scenario == "normal" || scenario == "partialCopy";
        if (scenario == "missingNote") QVERIFY(QFile::remove(stagedNote));
        if (scenario == "partialCopy") QVERIFY(QFile::copy(stagedNote, finalNote));
        if (scenario == "collision") {
            QFile conflict(finalNote);
            QVERIFY(conflict.open(QIODevice::NewOnly | QIODevice::WriteOnly));
            QCOMPARE(conflict.write("Existing note"),13);
        }
        if (scenario == "wrongNote" || scenario == "tamperedDb") {
            QFile file(scenario == "wrongNote" ? stagedNote : stage + "/library.sqlite");
            QVERIFY(file.open(QIODevice::Append));
            QCOMPARE(file.write("tampered"), 8);
        }
        if (scenario == "cancel") {
            qputenv("ELLA_APP_DATA_DIR", profile.path().toUtf8());
            const bool ok = WorkspaceService().cancelPendingRestore();
            qputenv("ELLA_APP_DATA_DIR", data.path().toUtf8());
            QVERIFY(ok);
        }
        launchProbe(profile.path(), restore ? "restored" : (scenario == "cancel" ? "original" : "failed"));
        QVERIFY(!QFile::exists(pending));
        QVERIFY(!QFile::exists(stage));
        launchProbe(profile.path(), restore ? "restored" : "original");
        if (scenario == "collision") QCOMPARE(contents(finalNote),QByteArray("Existing note"));
        if (scenario == "normal") {
            launchProbe(profile.path(),"restage");
            launchProbe(profile.path(),"secondRestore");
        }
    }
    void limitsIncludeBothBoundaries() {
        constexpr qint64 half = 512ll*1024*1024, total = 2*half;
        QVERIFY(WorkspaceService::archiveSizeAllowed(0,half));
        QVERIFY(!WorkspaceService::archiveSizeAllowed(0,half+1));
        QVERIFY(WorkspaceService::archiveSizeAllowed(half,half));
        QVERIFY(WorkspaceService::archiveSizeAllowed(total,0));
        QVERIFY(!WorkspaceService::archiveSizeAllowed(total,1));
        QVERIFY(!WorkspaceService::archiveSizeAllowed(total,-1));
        QVERIFY(!WorkspaceService::archiveSizeAllowed(1,std::numeric_limits<qint64>::max()));
    }
    void officeExtractionPreservesSourceLocations() {
        const QString docx=data.filePath("research.docx");
        { QZipWriter zip(docx); zip.addFile("word/document.xml",QByteArray("<w:document xmlns:w='urn:word'><w:body><w:p><w:r><w:t>Control systems</w:t></w:r></w:p><w:p><w:r><w:t>Laplace transform</w:t></w:r></w:p></w:body></w:document>")); zip.close(); }
        ContentExtractor extractor; auto result=extractor.extract(docx,"","docx");
        QVERIFY2(result.error.isEmpty(),qPrintable(result.error)); QCOMPARE(result.passages.size(),2);
        QCOMPARE(result.passages[1].toMap()["pageNumber"].toInt(),2);
        QVERIFY(result.text.contains("Laplace"));
        const QString pptx=data.filePath("slides.pptx");
        { QZipWriter zip(pptx); zip.addFile("ppt/slides/slide2.xml",QByteArray("<a:p xmlns:a='urn:drawing'><a:t>Second slide</a:t></a:p>")); zip.addFile("ppt/slides/slide1.xml",QByteArray("<a:p xmlns:a='urn:drawing'><a:t>First slide</a:t></a:p>")); zip.close(); }
        result=extractor.extract(pptx,"","pptx"); QCOMPARE(result.passages.size(),2);
        QCOMPARE(result.passages.first().toMap()["text"].toString(),QString("First slide"));
        QCOMPARE(result.passages.last().toMap()["anchorType"].toString(),QString("slide"));
    }
    void malformedOfficeFailsWithoutPartialContent() {
        const QString path=data.filePath("bad.docx");
        {QZipWriter zip(path); zip.addFile("word/document.xml",QByteArray("<document><p>broken")); zip.close();}
        const auto result=ContentExtractor().extract(path,"","docx"); QVERIFY(!result.error.isEmpty()); QVERIFY(result.text.isEmpty());
    }
    void pdfPassagesKeepPageNumbers() {
        const QString path=data.filePath("paper.pdf");
        QByteArray pdf("%PDF-1.4\n");
        QVector<qsizetype> offsets(8);
        const auto addObject=[&](int number,const QByteArray& body) {
            offsets[number]=pdf.size();
            pdf+=QByteArray::number(number)+" 0 obj\n"+body+"\nendobj\n";
        };
        addObject(1,"<< /Type /Catalog /Pages 2 0 R >>");
        addObject(2,"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>");
        addObject(3,"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 7 0 R >> >> /Contents 4 0 R >>");
        const QByteArray first="BT /F1 18 Tf 72 720 Td (First page memory) Tj ET";
        addObject(4,"<< /Length "+QByteArray::number(first.size())+" >>\nstream\n"+first+"\nendstream");
        addObject(5,"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 7 0 R >> >> /Contents 6 0 R >>");
        const QByteArray second="BT /F1 18 Tf 72 720 Td (Second page recall) Tj ET";
        addObject(6,"<< /Length "+QByteArray::number(second.size())+" >>\nstream\n"+second+"\nendstream");
        addObject(7,"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>");
        const qsizetype xref=pdf.size();
        pdf+="xref\n0 8\n0000000000 65535 f \n";
        for(int i=1;i<8;++i) pdf+=QByteArray::number(offsets[i]).rightJustified(10,'0')+" 00000 n \n";
        pdf+="trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n"+QByteArray::number(xref)+"\n%%EOF\n";
        QFile file(path); QVERIFY(file.open(QIODevice::WriteOnly)); QCOMPARE(file.write(pdf),pdf.size()); file.close();
        auto result=ContentExtractor().extract(path,"application/pdf","pdf");
        QVERIFY2(result.error.isEmpty(),qPrintable(result.error)); QCOMPARE(result.passages.size(),2);
        QCOMPARE(result.passages.last().toMap()["pageNumber"].toInt(),2);
    }
    void notesBackupAndRestoreAreSourceSafe() {
        NoteManager notes; auto note=notes.createNote("Research","","","","","<p>Original insight</p>"); QVERIFY(!note.isEmpty());
        const int id=note["id"].toInt(); QVERIFY(notes.saveNote(id,"Research","","","","","<p>Updated insight</p>"));
        const QString original=note["path"].toString();
        WorkspaceService service; QSignalSpy completed(&service,&WorkspaceService::operationFinished);
        const QString archive=data.filePath("library.ella-backup"); QVERIFY(service.backupLibrary(archive)["queued"].toBool());
        QTRY_COMPARE_WITH_TIMEOUT(completed.size(),1,15000); QVERIFY2(completed.takeFirst()[0].toMap()["ok"].toBool(),qPrintable(service.status()));
        QZipReader zip(archive); QVERIFY(zip.fileData("notes/"+QString::number(id)+".md").contains("Updated insight"));
        QVERIFY(!zip.fileData("library.sqlite").isEmpty());
        QVERIFY(service.restoreLibrary(archive)["queued"].toBool());
        QTRY_COMPARE_WITH_TIMEOUT(completed.size(),1,15000); auto restored=completed.takeFirst()[0].toMap();
        QVERIFY2(restored["ok"].toBool(),qPrintable(restored["error"].toString())); QVERIFY(restored["restartRequired"].toBool());
        QVERIFY(QFile::exists(original)); QVERIFY(QFile::exists(AppConfig::databasePath()));
        QVERIFY(service.cancelPendingRestore());
        QVERIFY(!service.restorePending());
    }
    void assistantSchemaIsBoundedAndBackedUp() {
        QSqlDatabase db=DatabaseManager::instance().database(); QSqlQuery version(db); QVERIFY(version.exec("PRAGMA user_version")); QVERIFY(version.next()); QCOMPARE(version.value(0).toInt(),DatabaseManager::schemaVersion);
        const QString now="2026-12-04T00:00:00Z",conversation="conversation-1",user="message-user",answer="message-answer";
        QSqlQuery insert(db); insert.prepare("INSERT INTO assistant_conversations(id,title,provider_mode,status,created_at,updated_at) VALUES(?,?,?,?,?,?)");
        for(const QVariant& value:QVariantList{conversation,"Test conversation","local","active",now,now})insert.addBindValue(value); QVERIFY(insert.exec());
        insert.prepare("INSERT INTO assistant_messages(id,conversation_id,sequence,role,status,content,created_at,completed_at) VALUES(?,?,?,?,?,?,?,?)");
        for(const QVariant& value:QVariantList{user,conversation,0,"user","completed","What did I learn?",now,now})insert.addBindValue(value); QVERIFY(insert.exec());
        insert.prepare("INSERT INTO assistant_messages(id,conversation_id,sequence,role,status,content,provider,model,created_at,completed_at) VALUES(?,?,?,?,?,?,?,?,?,?)");
        for(const QVariant& value:QVariantList{answer,conversation,1,"assistant","completed","A cited answer.","fake","fake-model",now,now})insert.addBindValue(value); QVERIFY(insert.exec());
        insert.prepare("INSERT INTO assistant_citations(message_id,ordinal,file_id,passage_ordinal,title,locator_json,excerpt_sha256) VALUES(?,0,42,3,'Source','{}',?)"); insert.addBindValue(answer); insert.addBindValue(QString(64,'a')); QVERIFY(insert.exec());
        insert.prepare("INSERT INTO memory_suggestions(id,message_id,proposed_text,category,rationale,status,created_at) VALUES('suggestion-1',?,'Prefers cited answers','preference','Explicit preference','approved',?)"); insert.addBindValue(answer); insert.addBindValue(now); QVERIFY(insert.exec());
        QVERIFY(QSqlQuery(db).exec("INSERT INTO assistant_memories(id,suggestion_id,memory_text,category,provenance_json,created_at,updated_at) VALUES('memory-1','suggestion-1','Prefers cited answers','preference','{}','2026-12-04T00:00:00Z','2026-12-04T00:00:00Z')"));
        QSqlQuery invalid(db); QVERIFY(!invalid.exec("INSERT INTO assistant_messages(id,conversation_id,sequence,role,status,created_at) VALUES('bad','conversation-1',2,'tool','completed','2026-12-04T00:00:00Z')"));
        WorkspaceService service; QSignalSpy completed(&service,&WorkspaceService::operationFinished); const QString archive=data.filePath("assistant.ella-backup"); QVERIFY(service.backupLibrary(archive)["queued"].toBool());
        QTRY_COMPARE_WITH_TIMEOUT(completed.size(),1,15000); QVERIFY2(completed.takeFirst()[0].toMap()["ok"].toBool(),qPrintable(service.status())); QZipReader zip(archive); const QJsonObject exported=QJsonDocument::fromJson(zip.fileData("assistant.json")).object(); QCOMPARE(exported["conversations"].toArray().size(),1); QCOMPARE(exported["memories"].toArray().size(),1);
        QVERIFY(QSqlQuery(db).exec("DELETE FROM assistant_conversations WHERE id='conversation-1'")); QSqlQuery count(db); QVERIFY(count.exec("SELECT COUNT(*) FROM assistant_messages WHERE conversation_id='conversation-1'")); QVERIFY(count.next()); QCOMPARE(count.value(0).toInt(),0);
    }
    void shareableExportsAreExplicitAndPrivateByDefault() {
        NoteManager notes;
        const auto note = notes.createNote("Visible title","PRIVATE_DOMAIN","","","","<p>Share body</p>");
        const auto removed = notes.createNote("PRIVATE_REMOVED","","","","", "<p>PRIVATE_REMOVED</p>");
        QVERIFY(!note.isEmpty() && !removed.isEmpty());
        const auto id = note["id"].toInt();
        QSqlQuery q(DatabaseManager::instance().database());
        QVERIFY(q.exec(QString("UPDATE files SET removed_at='now' WHERE id=%1").arg(removed["id"].toInt())));
        QVERIFY(q.exec(QString("INSERT INTO annotations(file_id,target_type,annotation_type,content,created_at,updated_at) VALUES(%1,'text','note','Share annotation','now','now')").arg(id)));
        QVERIFY(q.exec(QString("INSERT INTO document_notes(file_id,title,body,created_at,updated_at) VALUES(%1,'Visible','Share document','now','now')").arg(id)));
        QVERIFY(q.exec("INSERT INTO assistant_conversations(id,title,created_at,updated_at) VALUES('private','PRIVATE_TITLE','now','now')"));
        QVERIFY(q.exec("INSERT INTO assistant_messages(id,conversation_id,sequence,role,status,content,created_at) VALUES('private-msg','private',0,'assistant','completed','PRIVATE_MESSAGE','now')"));
        QVERIFY(q.exec("INSERT INTO memory_suggestions(id,message_id,proposed_text,created_at) VALUES('private-suggestion','private-msg','PRIVATE_SUGGESTION','now')"));
        QVERIFY(q.exec("INSERT INTO assistant_memories(id,suggestion_id,memory_text,created_at,updated_at,deleted_at) VALUES('private-memory','private-suggestion','PRIVATE_DELETED','now','now','now')"));
        QVERIFY(q.exec("INSERT INTO assistant_memories(id,memory_text,created_at,updated_at) VALUES('private-active','PRIVATE_ACTIVE','now','now')"));
        WorkspaceService service;
        QSignalSpy done(&service, &WorkspaceService::operationFinished);
        for (int mask : {7, 1, 2, 4, 0}) {
            const auto path = data.filePath(QString("selected-%1.ella-export").arg(mask));
            const auto queued = mask == 7 ? service.exportKnowledge(path)
                                          : service.exportKnowledge(path, mask & 1, mask & 2, mask & 4);
            QVERIFY(queued["queued"].toBool());
            QTRY_COMPARE_WITH_TIMEOUT(done.size(), 1, 5000);
            const bool ok = done.takeFirst().first().toMap()["ok"].toBool();
            if (!mask) { QVERIFY(!ok); QVERIFY(!QFile::exists(path)); continue; }
            QVERIFY2(ok, qPrintable(service.status()));
            QZipReader zip(path);
            QByteArray content;
            for (const auto& entry : zip.fileInfoList()) {
                QVERIFY(entry.filePath == "manifest.json" || entry.filePath == "annotations.json" ||
                        entry.filePath.startsWith("notes/"));
                content.append(zip.fileData(entry.filePath));
            }
            QVERIFY(!content.contains("PRIVATE_"));
            QVERIFY(!content.contains("author:"));
            QVERIFY(!content.contains("source_path"));
            QVERIFY(!content.contains(data.path().toUtf8()));
            QCOMPARE(content.contains("Share body"), bool(mask & 1));
            QCOMPARE(content.contains("Share annotation"), bool(mask & 2));
            QCOMPARE(content.contains("Share document"), bool(mask & 4));
            QVERIFY(service.restoreLibrary(path)["queued"].toBool());
            QTRY_COMPARE_WITH_TIMEOUT(done.size(), 1, 5000);
            QVERIFY(!done.takeFirst().first().toMap()["ok"].toBool());
            QVERIFY(!service.restorePending());
        }
    }
    void backupPreflightProtectsDestination() {
        WorkspaceService service;
        QSignalSpy done(&service, &WorkspaceService::operationFinished);
        const auto path = data.filePath("retained-backup.ella-backup");
        QFile existing(path);
        QVERIFY(existing.open(QIODevice::WriteOnly));
        QCOMPARE(existing.write("prior"), 5);
        existing.close();
        QSqlQuery q(DatabaseManager::instance().database());
        QVERIFY(q.exec("PRAGMA user_version=9999"));
        QVERIFY(service.backupLibrary(path)["queued"].toBool());
        QTRY_COMPARE_WITH_TIMEOUT(done.size(), 1, 5000);
        QVERIFY(q.exec(QString("PRAGMA user_version=%1").arg(DatabaseManager::schemaVersion)));
        QVERIFY(!done.takeFirst().first().toMap()["ok"].toBool());
        QCOMPARE(contents(path), QByteArray("prior"));
        QVERIFY(service.backupLibrary(path)["queued"].toBool());
        service.cancelOperation();
        QTRY_COMPARE_WITH_TIMEOUT(done.size(), 1, 5000);
        QVERIFY(!done.takeFirst().first().toMap()["ok"].toBool());
        QCOMPARE(contents(path), QByteArray("prior"));
    }
    void privateFilesAreNotArchiveDestinations() {
        WorkspaceService service;
        QSignalSpy done(&service,&WorkspaceService::operationFinished);
        QVERIFY(QDir().mkpath(data.filePath("restore-test01/notes")));
        for (const auto* name : {"desktop.lock","pending-restore.json","ella.db","ella.db-wal",
                                 "restore-test01/library.sqlite","confused.ella-export"}) {
            QVERIFY(service.backupLibrary(data.filePath(name))["queued"].toBool());
            QTRY_COMPARE_WITH_TIMEOUT(done.size(),1,5000);
            QVERIFY(!done.takeFirst().first().toMap()["ok"].toBool());
        }
        QVERIFY(service.exportKnowledge(data.filePath("save.ella-backup"))["queued"].toBool());
        QTRY_COMPARE_WITH_TIMEOUT(done.size(),1,5000);
        QVERIFY(!done.takeFirst().first().toMap()["ok"].toBool());
        // A malformed request cannot turn stage cleanup into deletion of a
        // directory that merely resembles one ELLA created.
        QFile holder(data.filePath("restore-test01/library.sqlite"));
        QVERIFY(holder.open(QIODevice::WriteOnly));
        QCOMPARE(holder.write("Unrelated file"),14);
        holder.close();
        QFile pending(data.filePath("pending-restore.json"));
        QVERIFY(pending.open(QIODevice::WriteOnly));
        pending.write(QJsonDocument(QJsonObject{{"stage",data.filePath("restore-test01")}}).toJson());
        pending.close();
        QString error;
        QVERIFY(!WorkspaceService::applyPendingRestore(&error));
        QVERIFY(!service.restorePending());
        QCOMPARE(contents(holder.fileName()),QByteArray("Unrelated file"));
    }
    void invalidRestoreLeavesLibraryUntouched() {
        const QString invalid=data.filePath("invalid.zip");
        {QZipWriter zip(invalid); zip.addFile("../escape",QByteArray("bad")); zip.close();}
        WorkspaceService service; QSignalSpy completed(&service,&WorkspaceService::operationFinished);
        service.restoreLibrary(invalid); QTRY_COMPARE_WITH_TIMEOUT(completed.size(),1,5000);
        QVERIFY(!completed.first()[0].toMap()["ok"].toBool()); QVERIFY(QFile::exists(AppConfig::databasePath()));
    }
    void sourceNotesHaveBacklinks() {
        const QString path=data.filePath("source.txt"); QFile file(path); QVERIFY(file.open(QIODevice::WriteOnly)); file.write("Quoted text"); file.close();
        FileListModel model; model.importFiles({path}); QSqlQuery q(DatabaseManager::instance().database()); q.prepare("SELECT id FROM files WHERE path=?"); q.addBindValue(path); QVERIFY(q.exec()); QVERIFY(q.next());
        const int id=q.value(0).toInt(); WorkspaceService service; auto note=service.createSourceNote(id,"Insight","Quoted text",{{"locator","Paragraph 1"}});
        QVERIFY(note["ok"].toBool()); QCOMPARE(service.backlinks(id).size(),1);
    }
};
QTEST_MAIN(WorkspaceTests)
#include "WorkspaceTests.moc"
