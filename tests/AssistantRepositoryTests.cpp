#include <QtTest>
#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDir>
#include <QFile>
#include <QSqlQuery>
#include <QStandardPaths>
#include "assistant/AssistantRepository.h"
#include "core/AppConfig.h"
#include "database/DatabaseManager.h"

class AssistantRepositoryTests final : public QObject
{
    Q_OBJECT
private slots:
    void initTestCase(){QStandardPaths::setTestModeEnabled(true);const QString root=QDir(QCoreApplication::applicationDirPath()).filePath("test_runtime/assistant_repository");QDir(root).removeRecursively();QVERIFY(QDir().mkpath(root));qputenv("ELLA_APP_DATA_DIR",root.toUtf8());QVERIFY(DatabaseManager::instance().initialize());}
    void init(){QSqlDatabase db=DatabaseManager::instance().database();for(const QString& table:QStringList{"assistant_citations","assistant_messages","assistant_conversations","passage_fts","passages","files"})QVERIFY(QSqlQuery(db).exec("DELETE FROM "+table));}
    void retrievesBoundedDeterministicGrounding(){seed();AssistantRepository repository;QString error;const QVariantList contexts=repository.retrieveGrounding("What does the evidence say about Laplace?",12,&error);QVERIFY2(error.isEmpty(),qPrintable(error));QCOMPARE(contexts.size(),1);const QVariantMap item=contexts.first().toMap();QCOMPARE(item.size(),6);QCOMPARE(item["file_id"].toInt(),1);QCOMPARE(item["passage_ordinal"].toInt(),0);QCOMPARE(item["text"].toString(),QString("Laplace transforms support control analysis."));QCOMPARE(item["sha256"].toString().size(),64);}
    void persistsOnlyValidatedTerminalCitations(){seed();AssistantRepository repository;QString error;const QVariantList contexts=repository.retrieveGrounding("Laplace control",12,&error);const QVariantMap turn=repository.beginTurn("Explain Laplace control","local",{},&error);QVERIFY2(!turn.isEmpty(),qPrintable(error));QVERIFY(repository.completeTurn(turn["assistantMessageId"].toString(),"A grounded answer.","local","test-model",{contexts.first().toMap()["id"]},contexts,&error));const QVariantList messages=repository.messages(turn["conversationId"].toString());QCOMPARE(messages.size(),2);QCOMPARE(messages.last().toMap()["status"].toString(),QString("completed"));QCOMPARE(messages.last().toMap()["citations"].toList().size(),1);}
    void rejectsUnknownAndChangedCitationsAtomically(){seed();AssistantRepository repository;QString error;const QVariantList contexts=repository.retrieveGrounding("Laplace",12,&error);QVariantMap turn=repository.beginTurn("Question","local",{},&error);QVERIFY(!repository.completeTurn(turn["assistantMessageId"].toString(),"Answer","local","model",{"excerpt-unknown"},contexts,&error));QVERIFY(QSqlQuery(DatabaseManager::instance().database()).exec("UPDATE passages SET text='Changed evidence' WHERE file_id=1"));QVERIFY(!repository.completeTurn(turn["assistantMessageId"].toString(),"Answer","local","model",{contexts.first().toMap()["id"]},contexts,&error));QCOMPARE(repository.messages(turn["conversationId"].toString()).last().toMap()["status"].toString(),QString("pending"));}
    void revokedMemoryAnswersStayInTranscriptOnly_data() {
        QTest::addColumn<QString>("action");
        for (const auto action : {"delete","expire","edit"}) QTest::newRow(action) << QString(action);
    }
    void revokedMemoryAnswersStayInTranscriptOnly() {
        QFETCH(QString,action);
        AssistantRepository repo;
        QString error;
        QVERIFY(repo.createPersonalMemory("personal","My notebook color is indigo.","preference",&error));
        const auto memory=repo.memories().first().toMap()["id"].toString();
        const auto turn=repo.beginTurn("What is my preferred color?","local",{},&error);
        const auto id=turn["conversationId"].toString();
        const QVariantMap trace{{"inputs",QVariantList{memory,"local-preferences"}}};
        QVERIFY(repo.completeTurn(turn["assistantMessageId"].toString(),"Indigo","local","fixture",
                                  {},{},&error,{{"context",trace}}));
        QCOMPARE(repo.recentHistory(id).last().toMap()["text"].toString(),"Indigo");
        QVERIFY(repo.digest(id).contains("Indigo"));
        if (action=="delete") QVERIFY(repo.deleteMemory(memory,&error));
        else if (action=="expire") QVERIFY(repo.setExpiry(memory,"2000-01-01"));
        else {
            QTest::qWait(10);
            QVERIFY(repo.updateMemory(memory,"My notebook color is bronze.","preference",&error));
        }
        const auto history=repo.recentHistory(id);
        QCOMPARE(history.size(),2);
        QVERIFY(!history.last().toMap()["text"].toString().contains("Indigo"));
        QVERIFY(!repo.digest(id).contains("Indigo"));
        QCOMPARE(repo.messages(id).last().toMap()["content"].toString(),"Indigo");
        if (action=="edit") QVERIFY(repo.deleteMemory(memory,&error));
    }
    void nullResponseTerminationIsDurable(){
        for(const QString& status:QStringList{"failed","interrupted"}){
            AssistantRepository repository;
            QString error;
            const QVariantMap turn=repository.beginTurn("Question","local",{},&error);
            QVERIFY2(!turn.isEmpty(),qPrintable(error));
            QVERIFY2(repository.terminateTurn(turn["assistantMessageId"].toString(),status,QString(),"cancelled",&error),qPrintable(error));
            AssistantRepository reopened;
            const QVariantMap message=reopened.messages(turn["conversationId"].toString()).last().toMap();
            QCOMPARE(message["status"].toString(),status);
            QCOMPARE(message["content"].toString(),QStringLiteral(""));
            QVERIFY(!repository.terminateTurn(turn["assistantMessageId"].toString(),status,QString(),"cancelled",&error));
        }
    }
    void interruptedTurnIsDurable(){seed();AssistantRepository repository;QString error;const QVariantMap turn=repository.beginTurn("Question","cloud",{},&error);QVERIFY(repository.terminateTurn(turn["assistantMessageId"].toString(),"interrupted","Partial","cancelled",&error));const QVariantMap message=repository.messages(turn["conversationId"].toString()).last().toMap();QCOMPARE(message["status"].toString(),QString("interrupted"));QCOMPARE(message["content"].toString(),QString("Partial"));}
    void memoryRequiresExplicitReviewAndSupportsControl(){seed();AssistantRepository repository;QString error;const QVariantList contexts=repository.retrieveGrounding("Laplace",12,&error);const QVariantMap turn=repository.beginTurn("Question","local",{},&error);QVERIFY(repository.completeTurn(turn["assistantMessageId"].toString(),"Answer","local","model",{contexts.first().toMap()["id"]},contexts,&error));QVERIFY(repository.suggestMemory(turn["assistantMessageId"].toString(),"Prefers concise cited answers","preference","User requested this",&error));QCOMPARE(repository.approvedMemories().size(),0);const QString suggestionId=repository.memorySuggestions().first().toMap()["id"].toString();QVERIFY(repository.reviewMemorySuggestion(suggestionId,true,&error));QCOMPARE(repository.approvedMemories().size(),1);const QString memoryId=repository.memories().first().toMap()["id"].toString();QVERIFY(repository.updateMemory(memoryId,"Prefers concise grounded answers","preference",&error));QCOMPARE(repository.approvedMemories().first().toMap()["text"].toString(),QString("Prefers concise grounded answers"));QVERIFY(repository.deleteMemory(memoryId,&error));QCOMPARE(repository.approvedMemories().size(),0);QVERIFY(!repository.reviewMemorySuggestion(suggestionId,true,&error));}
    void executionDraftRequiresProvenanceAndSingleExplicitHandoff(){seed();AssistantRepository repository;QString error;QVERIFY(!repository.createExecutionDraft("missing","Run something","",&error));const QVariantList contexts=repository.retrieveGrounding("Laplace",12,&error);const QVariantMap turn=repository.beginTurn("Question","local",{},&error);QVERIFY(repository.completeTurn(turn["assistantMessageId"].toString(),"Answer","local","model",{contexts.first().toMap()["id"]},contexts,&error));QVERIFY(repository.createExecutionDraft(turn["assistantMessageId"].toString(),"Prepare a deterministic report","Explicit user choice",&error));const QVariantMap stored=repository.executionDrafts(turn["conversationId"].toString()).first().toMap();QCOMPARE(stored["status"].toString(),QString("draft"));const QVariantMap handoff=repository.handoffExecutionDraft(stored["id"].toString(),&error);QCOMPARE(handoff["objective"].toString(),QString("Prepare a deterministic report"));QVERIFY(repository.handoffExecutionDraft(stored["id"].toString(),&error).isEmpty());}
    void recoversIncompleteTurnsAndExposesRedactedActivity(){seed();AssistantRepository repository;QString error;const QVariantMap turn=repository.beginTurn("Sensitive question","local",{},&error);QCOMPARE(repository.recoverIncompleteTurns(&error),1);const QVariantMap message=repository.messages(turn["conversationId"].toString()).last().toMap();QCOMPARE(message["status"].toString(),QString("interrupted"));QCOMPARE(message["errorCode"].toString(),QString("app_restart"));const QVariantList events=repository.activity();QVERIFY(events.size()>=2);for(const QVariant& raw:events){const QString metadata=raw.toMap()["metadataJson"].toString();QVERIFY(!metadata.contains("Sensitive question"));QVERIFY(!metadata.contains("Laplace transforms"));}}
private:
    void seed(){QSqlDatabase db=DatabaseManager::instance().database();QSqlQuery file(db);QVERIFY(file.exec("INSERT INTO files(id,path,name,extension,mime_type,size_bytes,status,technical_domain,subject,subtopic,location,source,author,document_type,remarks) VALUES(1,'C:/source.txt','Source','txt','text/plain',42,0,'Research','Control','','','','','text','')"));QSqlQuery passage(db);QVERIFY(passage.exec("INSERT INTO passages(id,file_id,ordinal,text,anchor_type,page_number,locator) VALUES(11,1,0,'Laplace transforms support control analysis.','paragraph',2,'Paragraph 3')"));QVERIFY(QSqlQuery(db).exec("INSERT INTO passage_fts(passage_id,file_id,content_text) VALUES(11,1,'Laplace transforms support control analysis.')"));}
};
QTEST_MAIN(AssistantRepositoryTests)
#include "AssistantRepositoryTests.moc"
