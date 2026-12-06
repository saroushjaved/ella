#include <QtTest>
#include <QCoreApplication>
#include <QDir>
#include <QSettings>
#include <QSqlQuery>
#include <QStandardPaths>
#include "assistant/AssistantCoordinator.h"
#include "assistant/AssistantService.h"
#include "database/DatabaseManager.h"

class AssistantCoordinatorTests final:public QObject
{
    Q_OBJECT
private slots:
    void initTestCase(){QStandardPaths::setTestModeEnabled(true);const QString root=QDir(QCoreApplication::applicationDirPath()).filePath("test_runtime/assistant_coordinator");QDir(root).removeRecursively();QVERIFY(QDir().mkpath(root));qputenv("ELLA_APP_DATA_DIR",root.toUtf8());QCoreApplication::setOrganizationName("EllaTests");QCoreApplication::setApplicationName("AssistantCoordinatorTests");QSettings::setDefaultFormat(QSettings::IniFormat);QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,root);QSettings().clear();QVERIFY(DatabaseManager::instance().initialize());}
    void init(){QSqlDatabase db=DatabaseManager::instance().database();for(const QString& table:QStringList{"assistant_citations","assistant_messages","assistant_conversations","passage_fts","passages","files"})QVERIFY(QSqlQuery(db).exec("DELETE FROM "+table));QVERIFY(QSqlQuery(db).exec("INSERT INTO files(id,path,name,extension,mime_type,size_bytes,status,technical_domain,subject,subtopic,location,source,author,document_type,remarks) VALUES(1,'C:/source.txt','Source','txt','text/plain',42,0,'Research','Control','','','','','text','')"));QVERIFY(QSqlQuery(db).exec("INSERT INTO passages(id,file_id,ordinal,text,anchor_type,page_number,locator) VALUES(11,1,0,'Grounded evidence supports this answer.','paragraph',1,'Paragraph 1')"));QVERIFY(QSqlQuery(db).exec("INSERT INTO passage_fts(passage_id,file_id,content_text) VALUES(11,1,'Grounded evidence supports this answer.')"));}
    void groundedTurnReachesDurableTerminalState(){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);AssistantCoordinator coordinator(&service,nullptr,true);QVERIFY(coordinator.ask("What grounded evidence supports this answer?"));QTRY_VERIFY_WITH_TIMEOUT(!coordinator.active(),3000);const QVariantList messages=coordinator.messages();QCOMPARE(messages.size(),2);const QVariantMap answer=messages.last().toMap();QCOMPARE(answer["status"].toString(),QString("completed"));QCOMPARE(answer["provider"].toString(),QString("fake"));QCOMPARE(answer["citations"].toList().size(),1);QVERIFY(!answer["content"].toString().isEmpty());}
    void explicitExecutionIntentCreatesDraftWithoutAnotherProviderTurn(){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);AssistantCoordinator coordinator(&service,nullptr,true);QVERIFY(!coordinator.submit("Prepare report","execution"));QVERIFY(coordinator.submit("What grounded evidence supports this answer?","assistant"));QTRY_VERIFY_WITH_TIMEOUT(!coordinator.active(),3000);const int messageCount=coordinator.messages().size();QVERIFY(coordinator.submit("Prepare a deterministic report","execution"));QCOMPARE(coordinator.messages().size(),messageCount);QCOMPARE(coordinator.executionDrafts().size(),1);const QString id=coordinator.executionDrafts().first().toMap()["id"].toString();QVERIFY(!coordinator.handoffExecutionDraft(id).isEmpty());QVERIFY(coordinator.handoffExecutionDraft(id).isEmpty());}
};
QTEST_MAIN(AssistantCoordinatorTests)
#include "AssistantCoordinatorTests.moc"
