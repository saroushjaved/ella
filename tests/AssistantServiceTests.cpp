#include <QtTest>
#include "assistant/AssistantService.h"
#include <QTemporaryDir>
#include <QSettings>
#include <QCryptographicHash>

class AssistantServiceTests:public QObject {
 Q_OBJECT
 QVariantList contexts()const{return {QVariantMap{{"id","excerpt-1"},{"file_id",1},{"passage_ordinal",0},{"title","Source"},{"text","Grounded text"},{"sha256",QString(64,'a')}}};}
 QVariantList memories()const{return {QVariantMap{{"id","memory-1"},{"category","preference"},{"text","Use citations"}}};}
private slots:
 void initTestCase() {
     // Never start a configured personal provider from a test process.
     qputenv("ELLA_ASSISTANT_MODE", "simulation");
 }
 void cleanup() {
     qunsetenv("ELLA_ASSISTANT_OVERALL_MS");
     qunsetenv("ELLA_ASSISTANT_CANCEL_MS");
 }
 void structuredRoutingMetadata() {
     AssistantService service;
     QTRY_VERIFY_WITH_TIMEOUT(service.available(), 3000);
     QVariantMap style{{"tone","warm"},{"length","short"},{"language","auto"}};
     QVariantMap options{{"intent","chat"},{"route","local"},{"history",QVariantList{}},{"style",style}};
     QVERIFY(service.sendTurn("Hello", {}, {}, options));
     QTRY_COMPARE_WITH_TIMEOUT(service.requestState(), QString("succeeded"), 3000);
     const auto details = service.turnMetadata();
     QCOMPARE(details.value("reason").toString(), QString("simulation"));
     QCOMPARE(details.value("complexity").toString(), QString("routine"));
     QVERIFY(!details.value("externalAttempt").toBool());
     QCOMPARE(details.value("inputBytes").toInt(), 5);
     QCOMPARE(details.value("historyPairsTrimmed").toInt(), 0);
     QCOMPARE(details.value("maxOutputTokens").toInt(), 1024);
 }
 void allocatesUtf8BudgetAcrossFourPassages() {
     AssistantService service;
     QTRY_VERIFY_WITH_TIMEOUT(service.available(), 3000);
     QVariantList passages;
     const auto full = QString::fromUtf8("📚").repeated(2048);
     for(int i=1; i<=4; ++i) {
         auto item = contexts().first().toMap();
         item["id"] = "excerpt-" + QString::number(i);
         item["file_id"] = (i+1)/2;
         item["text"] = full;
         passages << item;
     }
     QVariantList history{QVariantMap{{"role","user"},{"text","Older question"}},
                          QVariantMap{{"role","assistant"},{"text","Older answer"}}};
     QVariantMap style{{"tone","warm"},{"length","detailed"},{"language","auto"}};
     QVariantMap options{{"intent","library"},{"route","auto"},{"history",history},{"style",style}};
     QVERIFY(service.sendTurn("Compare these reports", passages, memories(), options));
     QTRY_COMPARE_WITH_TIMEOUT(service.requestState(), QString("succeeded"), 3000);
     const auto details = service.turnMetadata();
     QCOMPARE(details.value("historyPairsTrimmed").toInt(), 1);
     QCOMPARE(details.value("excerptCountTrimmed").toInt(), 4);
     const auto supplied = service.suppliedContexts();
     QCOMPARE(supplied.size(), 4);
     for (int i = 0; i < supplied.size(); ++i) {
         const auto item = supplied[i].toMap();
         const auto text = item.value("text").toString();
         QVERIFY(full.startsWith(text));
         QVERIFY(text.size() >= 127 && text.size() < full.size());
         QVERIFY(text.isValidUtf16());
         QCOMPARE(item.value("id"), passages[i].toMap().value("id"));
         QCOMPARE(item.value("sha256").toString(),
                  QString::fromLatin1(QCryptographicHash::hash(text.toUtf8(), QCryptographicHash::Sha256).toHex()));
     }
     QVERIFY(!service.sendTurn(QString(6000, QChar(0x4eac)), passages, {}, options));
     QCOMPARE(service.errorCode(), QString("context_budget_exceeded"));
     QVERIFY(!service.active());
     QVERIFY(service.answerText().isEmpty());
     QVERIFY(service.suppliedContexts().isEmpty());
 }
 void recoversAfterStall_data() {
     QTest::addColumn<QString>("scenario");
     QTest::addColumn<QString>("partial");
     QTest::addColumn<QString>("code");
     QTest::newRow("before first chunk") << QString("timeout") << QString() << QString("first_response_timeout");
     QTest::newRow("after first chunk") << QString("idle_timeout") << QString("This is a ") << QString("idle_timeout");
     QTest::newRow("lost bridge") << QString("disconnect") << QString() << QString("disconnected");
     QTest::newRow("invalid json") << QString("malformed") << QString() << QString("protocol_error");
     QTest::newRow("oversized frame") << QString("oversized") << QString() << QString("frame_too_large");
     QTest::newRow("cancel deadline") << QString("cancel_timeout") << QString() << QString("cancel_timeout");
     QTest::newRow("overall deadline") << QString("timeout") << QString() << QString("overall_timeout");
 }
 void recoversAfterStall() {
     QFETCH(QString, scenario);
     QFETCH(QString, partial);
     QFETCH(QString, code);
     if (code=="overall_timeout") qputenv("ELLA_ASSISTANT_OVERALL_MS", "125");
     if (code=="cancel_timeout") qputenv("ELLA_ASSISTANT_CANCEL_MS", "125");
     AssistantService service;
     QTRY_VERIFY_WITH_TIMEOUT(service.available(), 3000);
     QVERIFY(service.sendPrompt("Stall", contexts(), {}, scenario));
     if (code=="cancel_timeout") service.cancel();
     qunsetenv("ELLA_ASSISTANT_OVERALL_MS");
     QTRY_COMPARE_WITH_TIMEOUT(service.requestState(), QString("failed"), 3500);
     QCOMPARE(service.answerText(), partial);
     QCOMPARE(service.errorCode(), code);
     QVERIFY(!service.active());
     QTRY_VERIFY_WITH_TIMEOUT(service.available(), 3000);
     QVERIFY(service.sendPrompt("Retry", contexts()));
     QTRY_COMPARE_WITH_TIMEOUT(service.requestState(), QString("succeeded"), 3000);
     QCOMPARE(service.answerText(), QString("This is a deterministic cited assistant answer."));
     QVERIFY(service.errorCode().isEmpty());
 }
 void terminalNotificationCanStartAnotherTurn() {
     AssistantService service;
     QTRY_VERIFY_WITH_TIMEOUT(service.available(), 3000);
     int completed = 0;
     connect(&service,&AssistantService::requestStateChanged,&service,[&]{
         if (service.requestState() == "succeeded" && ++completed == 1)
             QVERIFY(service.sendPrompt("Follow up",contexts()));
     });
     QVERIFY(service.sendPrompt("First",contexts()));
     QTRY_COMPARE_WITH_TIMEOUT(completed, 2, 3000);
     QVERIFY(!service.active());
 }
 void escapedRequestOverWireLimitCanRetry() {
     AssistantService service;
     QTRY_VERIFY_WITH_TIMEOUT(service.available(), 3000);
     auto context = contexts().first().toMap();
     context["text"] = QString(4096, QChar(1));
     QVERIFY(!service.sendPrompt(QString(8192, QChar(1)), {context}));
     QVERIFY(!service.active());
     QCOMPARE(service.errorCode(), QString("request_too_large"));
     QVERIFY(service.sendPrompt("Next", contexts()));
     QTRY_COMPARE_WITH_TIMEOUT(service.requestState(), QString("succeeded"), 3000);
 }
 void cancellationDuringStalledGenerationAndConfigurationFence() {
     AssistantService service;
     QTRY_VERIFY_WITH_TIMEOUT(service.available(), 3000);
     QVERIFY(service.sendPrompt("Stall", contexts(), {}, "timeout"));
     QVERIFY(!service.configureLocal("http://127.0.0.1:8000/v1","model"));
     service.reconnect();
     QVERIFY(service.active());
     service.cancel();
     QTRY_COMPARE_WITH_TIMEOUT(service.requestState(), QString("cancelled"), 3000);
     QVERIFY(service.sendPrompt("Next", contexts()));
     QTRY_COMPARE_WITH_TIMEOUT(service.requestState(), QString("succeeded"), 3000);
 }
 void successStreamsAndValidatesCitation(){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);QVERIFY(service.sendPrompt("What is grounded?",contexts(),memories(),"success"));QTRY_COMPARE_WITH_TIMEOUT(service.requestState(),QString("succeeded"),3000);QCOMPARE(service.answerText(),QString("This is a deterministic cited assistant answer."));QCOMPARE(service.citations().first().toMap().value("excerptId").toString(),QString("excerpt-1"));}
 void cancellationIsTerminal(){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);QVERIFY(service.sendPrompt("Cancel",contexts(),{},"cancellation"));service.cancel();service.cancel();QTRY_COMPARE_WITH_TIMEOUT(service.requestState(),QString("cancelled"),3000);}
 void failureTimeoutMalformedAndDisconnect(){for(const QString scenario:QStringList{"failure","timeout","malformed","disconnect"}){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);QVERIFY(service.sendPrompt("Test",contexts(),{},scenario));QTRY_COMPARE_WITH_TIMEOUT(service.requestState(),QString("failed"),3000);}}
 void rejectsAmbientAuthorityAndOversize(){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);QVariantMap context=contexts().first().toMap();context["path"]="C:/private";QVERIFY(!service.sendPrompt("No path",{context},{}));QVERIFY(!service.sendPrompt(QString(8193,'x'),{},{}));QVERIFY(!service.active());}
 void providerConfigurationIsExplicitAndFailClosed() {
     QTemporaryDir settingsRoot;
     QVERIFY(settingsRoot.isValid());
     QCoreApplication::setOrganizationName("EllaTests");
     QCoreApplication::setApplicationName("AssistantServiceTests");
     QSettings::setDefaultFormat(QSettings::IniFormat);
     QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,settingsRoot.path());
     AssistantService service;
     QVERIFY(!service.configureLocal("https://example.com/v1","model"));
     QVERIFY(!service.configureLocal("http://key@localhost/v1","model"));
     QVERIFY(!service.configureLocal("http://localhost:0/v1","model"));
     QVERIFY(service.configureLocal("http://127.0.0.1:8080/v1","local-model"));
     QCOMPARE(service.configuration().value("mode").toString(),QString("local"));
     QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);
     QVERIFY(!service.configureCloud("cloud-model","bad\nkey"));
     QVERIFY(service.configureCloud("cloud-model","test-secret"));
     QCOMPARE(service.configuration().value("mode").toString(),QString("cloud"));
     QVERIFY(service.configuration().value("cloudCredentialStored").toBool());
     QVERIFY(!QSettings().value("assistant/cloudKey").toString().contains("test-secret"));
     QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);
     QVERIFY(service.removeCloudCredential());
     QVERIFY(!QSettings().contains("assistant/cloudKey"));
     QVERIFY(!service.configuration().value("cloudCredentialStored").toBool());
     QVERIFY(service.simulationMode());
     QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);
 }
};
QTEST_MAIN(AssistantServiceTests)
#include "AssistantServiceTests.moc"
