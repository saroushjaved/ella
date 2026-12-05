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
    void interruptedTurnIsDurable(){seed();AssistantRepository repository;QString error;const QVariantMap turn=repository.beginTurn("Question","cloud",{},&error);QVERIFY(repository.terminateTurn(turn["assistantMessageId"].toString(),"interrupted","Partial","cancelled",&error));const QVariantMap message=repository.messages(turn["conversationId"].toString()).last().toMap();QCOMPARE(message["status"].toString(),QString("interrupted"));QCOMPARE(message["content"].toString(),QString("Partial"));}
private:
    void seed(){QSqlDatabase db=DatabaseManager::instance().database();QSqlQuery file(db);QVERIFY(file.exec("INSERT INTO files(id,path,name,extension,mime_type,size_bytes,status,technical_domain,subject,subtopic,location,source,author,document_type,remarks) VALUES(1,'C:/source.txt','Source','txt','text/plain',42,0,'Research','Control','','','','','text','')"));QSqlQuery passage(db);QVERIFY(passage.exec("INSERT INTO passages(id,file_id,ordinal,text,anchor_type,page_number,locator) VALUES(11,1,0,'Laplace transforms support control analysis.','paragraph',2,'Paragraph 3')"));QVERIFY(QSqlQuery(db).exec("INSERT INTO passage_fts(passage_id,file_id,content_text) VALUES(11,1,'Laplace transforms support control analysis.')"));}
};
QTEST_MAIN(AssistantRepositoryTests)
#include "AssistantRepositoryTests.moc"
