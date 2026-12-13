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
    void conversationWithEmptyLibraryAndIsolatedHistory()
    {
        QVERIFY(QSqlQuery(DatabaseManager::instance().database()).exec("DELETE FROM passage_fts"));
        AssistantService service;
        QTRY_VERIFY_WITH_TIMEOUT(service.available(), 3000);
        AssistantCoordinator coordinator(&service, nullptr, true);
        QVERIFY(!coordinator.submit("Find the missing Atlas report", "library"));
        QVERIFY(coordinator.messages().isEmpty());
        QVERIFY(coordinator.submit("Hi", "auto"));
        QTRY_VERIFY_WITH_TIMEOUT(!coordinator.active(), 3000);
        QCOMPARE(coordinator.messages().last().toMap()["intent"].toString(), QString("chat"));
        QVERIFY(coordinator.messages().last().toMap()["citations"].toList().isEmpty());
        QVERIFY(!coordinator.submit("Run a task", "execution"));
        QVERIFY(coordinator.submit("Call it Cedar", "chat"));
        QTRY_VERIFY_WITH_TIMEOUT(!coordinator.active(), 3000);
        const auto conversation = coordinator.currentConversationId();
        AssistantCoordinator reopened(&service, nullptr, true);
        reopened.openConversation(conversation);
        QVERIFY(reopened.submit("What did I call it?", "chat"));
        QTRY_VERIFY_WITH_TIMEOUT(!reopened.active(), 3000);
        QVERIFY(reopened.messages().last().toMap()["content"].toString().contains("Cedar"));
        reopened.newConversation();
        QVERIFY(reopened.submit("What did I call it?", "chat"));
        QTRY_VERIFY_WITH_TIMEOUT(!reopened.active(), 3000);
        QVERIFY(!reopened.messages().last().toMap()["content"].toString().contains("Cedar"));
    }
    void explicitMemoryReviewAndDeletion()
    {
        AssistantService service;
        AssistantCoordinator coordinator(&service, nullptr, true);
        QVERIFY(coordinator.submit("Remember that I prefer short answers", "auto"));
        QVERIFY(coordinator.memories().isEmpty());
        const auto suggestion = coordinator.memorySuggestions().first().toMap();
        QVERIFY(coordinator.reviewMemorySuggestion(suggestion["id"].toString(), true));
        const auto id = coordinator.memories().first().toMap()["id"].toString();
        QVERIFY(coordinator.updateMemory(id, "I prefer detailed answers", "preference"));
        coordinator.newConversation();
        QVERIFY(coordinator.submit("What do you remember about me?", "auto"));
        QVERIFY(coordinator.messages().last().toMap()["content"].toString().contains("detailed"));
        QVERIFY(coordinator.deleteMemory(id));
        QVERIFY(coordinator.submit("What do you remember about me?", "auto"));
        QVERIFY(coordinator.messages().last().toMap()["content"].toString().contains("no approved"));
    }
    void groundedTurnReachesDurableTerminalState(){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);AssistantCoordinator coordinator(&service,nullptr,true);QVERIFY(coordinator.ask("What grounded evidence supports this answer?"));QTRY_VERIFY_WITH_TIMEOUT(!coordinator.active(),3000);const QVariantList messages=coordinator.messages();QCOMPARE(messages.size(),2);const QVariantMap answer=messages.last().toMap();QCOMPARE(answer["status"].toString(),QString("completed"));QCOMPARE(answer["provider"].toString(),QString("fake"));QCOMPARE(answer["citations"].toList().size(),1);QVERIFY(!answer["content"].toString().isEmpty());}
    void liveManagedAnswer()
    {
        const QByteArray mode = qgetenv("ELLA_LIVE_MANAGED_TEST");
        if (mode != "local" && mode != "hybrid")
            QSKIP("Opt in with ELLA_LIVE_MANAGED_TEST=local or hybrid.");
        const bool hybrid = mode == "hybrid";
        QSqlQuery query(DatabaseManager::instance().database());
        QVERIFY(query.exec("UPDATE passages SET text='The fictional Atlas meeting is scheduled for Tuesday. "
                           "A separate review is on Wednesday.' WHERE id=11"));
        QVERIFY(query.exec("UPDATE passage_fts SET content_text='The fictional Atlas meeting is scheduled for Tuesday. "
                           "A separate review is on Wednesday.' WHERE passage_id=11"));
        AssistantService service;
        QVERIFY2(service.configureManaged(hybrid), qPrintable(service.statusMessage()));
        qInfo() << "Qwen placement" << service.configuration()["workerDevice"].toString();
        QTRY_VERIFY_WITH_TIMEOUT(service.available(), 20000);
        AssistantCoordinator coordinator(&service);
        QStringList stages;
        connect(&coordinator, &AssistantCoordinator::statusChanged, &coordinator, [&] {
            if (!stages.contains(coordinator.status())) stages.append(coordinator.status());
        });
        if (!hybrid) {
            QVERIFY(coordinator.submit("Hi", "auto"));
            QTRY_VERIFY_WITH_TIMEOUT(!coordinator.active(), 140000);
            const auto greeting = coordinator.messages().last().toMap();
            QCOMPARE(greeting["status"].toString(), QString("completed"));
            QCOMPARE(greeting["provider"].toString(), QString("local"));
            QVERIFY(greeting["citations"].toList().isEmpty());
            coordinator.newConversation();
        }
        if (hybrid) QVERIFY(coordinator.submit("Compare reading a paper on screen and on paper.", "chat"));
        else QVERIFY(coordinator.ask("Which day is the fictional Atlas meeting?"));
        QTRY_VERIFY_WITH_TIMEOUT(!coordinator.active(), 305000);
        const QVariantMap answer = coordinator.messages().last().toMap();
        QVERIFY2(answer["status"].toString() == "completed", qPrintable(service.statusMessage()));
        QCOMPARE(answer["provider"].toString(), hybrid ? QString("hybrid") : QString("local"));
        QCOMPARE(answer["citations"].toList().size(), hybrid ? 0 : 1);
        if (!hybrid) QVERIFY(answer["content"].toString().contains("Tuesday", Qt::CaseInsensitive));
        qInfo() << "Phase 1 live provider" << answer["provider"] << "intent" << answer["intent"];
        if (hybrid) {
            const QString history = stages.join(" ");
            QVERIFY(history.contains("Astra is planning"));
            QVERIFY(history.contains("Qwen is drafting"));
            QVERIFY(history.contains("Astra is reviewing"));
        }
        service.useSimulation();
        QVERIFY(!QSettings().value("assistant/astraQuestionDraftConsent").toBool());
    }
    void explicitExecutionIntentCreatesDraftWithoutAnotherProviderTurn(){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);AssistantCoordinator coordinator(&service,nullptr,true);QVERIFY(!coordinator.submit("Prepare report","execution"));QVERIFY(coordinator.submit("What grounded evidence supports this answer?","assistant"));QTRY_VERIFY_WITH_TIMEOUT(!coordinator.active(),3000);const int messageCount=coordinator.messages().size();QVERIFY(coordinator.submit("Prepare a deterministic report","execution"));QCOMPARE(coordinator.messages().size(),messageCount);QCOMPARE(coordinator.executionDrafts().size(),1);const QString id=coordinator.executionDrafts().first().toMap()["id"].toString();QVERIFY(!coordinator.handoffExecutionDraft(id).isEmpty());QVERIFY(coordinator.handoffExecutionDraft(id).isEmpty());}
};
QTEST_MAIN(AssistantCoordinatorTests)
#include "AssistantCoordinatorTests.moc"
