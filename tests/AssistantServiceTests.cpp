#include <QtTest>
#include "assistant/AssistantService.h"
#include <QTemporaryDir>
#include <QSettings>

class AssistantServiceTests:public QObject {
 Q_OBJECT
 QVariantList contexts()const{return {QVariantMap{{"id","excerpt-1"},{"file_id",1},{"passage_ordinal",0},{"title","Source"},{"text","Grounded text"},{"sha256",QString(64,'a')}}};}
 QVariantList memories()const{return {QVariantMap{{"id","memory-1"},{"category","preference"},{"text","Use citations"}}};}
private slots:
 void recoversAfterStall_data() {
     QTest::addColumn<QString>("scenario");
     QTest::addColumn<QString>("partial");
     QTest::newRow("before first chunk") << QString("timeout") << QString();
     QTest::newRow("after first chunk") << QString("idle_timeout") << QString("This is a ");
 }
 void recoversAfterStall() {
     QFETCH(QString, scenario);
     QFETCH(QString, partial);
     AssistantService service;
     QTRY_VERIFY_WITH_TIMEOUT(service.available(), 3000);
     QVERIFY(service.sendPrompt("Stall", contexts(), {}, scenario));
     QTRY_COMPARE_WITH_TIMEOUT(service.requestState(), QString("failed"), 3500);
     QCOMPARE(service.answerText(), partial);
     QTRY_VERIFY_WITH_TIMEOUT(service.available(), 3000);
     QVERIFY(service.sendPrompt("Retry", contexts()));
     QTRY_COMPARE_WITH_TIMEOUT(service.requestState(), QString("succeeded"), 3000);
     QCOMPARE(service.answerText(), QString("This is a deterministic cited assistant answer."));
 }
 void successStreamsAndValidatesCitation(){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);QVERIFY(service.sendPrompt("What is grounded?",contexts(),memories(),"success"));QTRY_COMPARE_WITH_TIMEOUT(service.requestState(),QString("succeeded"),3000);QCOMPARE(service.answerText(),QString("This is a deterministic cited assistant answer."));QCOMPARE(service.citations().first().toMap().value("excerptId").toString(),QString("excerpt-1"));}
 void cancellationIsTerminal(){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);QVERIFY(service.sendPrompt("Cancel",contexts(),{},"cancellation"));service.cancel();service.cancel();QTRY_COMPARE_WITH_TIMEOUT(service.requestState(),QString("cancelled"),3000);}
 void failureTimeoutMalformedAndDisconnect(){for(const QString scenario:QStringList{"failure","timeout","malformed","disconnect"}){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);QVERIFY(service.sendPrompt("Test",contexts(),{},scenario));QTRY_COMPARE_WITH_TIMEOUT(service.requestState(),QString("failed"),3000);}}
 void rejectsAmbientAuthorityAndOversize(){AssistantService service;QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);QVariantMap context=contexts().first().toMap();context["path"]="C:/private";QVERIFY(!service.sendPrompt("No path",{context},{}));QVERIFY(!service.sendPrompt(QString(8193,'x'),{},{}));QVERIFY(!service.active());}
 void providerConfigurationIsExplicitAndFailClosed(){QTemporaryDir settingsRoot;QVERIFY(settingsRoot.isValid());QCoreApplication::setOrganizationName("EllaTests");QCoreApplication::setApplicationName("AssistantServiceTests");QSettings::setDefaultFormat(QSettings::IniFormat);QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,settingsRoot.path());AssistantService service;QVERIFY(!service.configureLocal("https://example.com/v1","model"));QVERIFY(service.configureLocal("http://127.0.0.1:8080/v1","local-model"));QCOMPARE(service.configuration().value("mode").toString(),QString("local"));QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);QVERIFY(!service.configureCloud("cloud-model","bad\nkey"));QVERIFY(service.configureCloud("cloud-model","test-secret"));QCOMPARE(service.configuration().value("mode").toString(),QString("cloud"));QVERIFY(service.configuration().value("cloudCredentialStored").toBool());QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);service.useSimulation();QVERIFY(service.simulationMode());QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);}
};
QTEST_MAIN(AssistantServiceTests)
#include "AssistantServiceTests.moc"
