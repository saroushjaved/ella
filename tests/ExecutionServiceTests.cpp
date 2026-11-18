#include <QtTest>
#include "execution/ExecutionService.h"
#include <QTemporaryDir>
#include <QSettings>

class ExecutionServiceTests: public QObject {
 Q_OBJECT
private slots:
 void roundTripSuccess(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","success"); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("succeeded"),4000); QCOMPARE(service.progress(),100); QVERIFY(service.resultText().contains("completed")); }
 void cancellationAndRepeat(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","cancellation"); service.cancel(); service.cancel(); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("cancelled"),4000); }
 void timeoutAndDisconnect(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","timeout"); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("failed"),3000); QVERIFY(service.resultText().contains("timed out")); }
 void simulatedFailure(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","failure"); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("failed"),3000); QVERIFY(service.resultText().contains("simulated failure")); }
 void malformedResponse(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","malformed"); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("failed"),3000); QVERIFY(service.resultText().contains("malformed")); }
 void processDisconnect(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","disconnect"); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("failed"),3000); QVERIFY(service.resultText().contains("disconnected")); }
 void realModeRequiresExplicitConfiguration(){ qputenv("ELLA_ENGINE_MODE","real"); qunsetenv("ELLA_LOCALFORGE_STATE_ROOT"); qunsetenv("ELLA_LOCALFORGE_PROJECT_ID"); ExecutionService service; QVERIFY(!service.simulationMode()); QCOMPARE(service.connectionState(),QString("unavailable")); qputenv("ELLA_ENGINE_MODE","fake"); }
 void configurationValidationIsFailClosed(){ QTemporaryDir state,assets,settingsRoot; QVERIFY(state.isValid()&&assets.isValid()&&settingsRoot.isValid()); QCoreApplication::setOrganizationName("EllaTests"); QCoreApplication::setApplicationName("ExecutionServiceTests"); QSettings::setDefaultFormat(QSettings::IniFormat); QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,settingsRoot.path()); ExecutionService service; QVERIFY(!service.configureReal("relative",assets.path(),"bad-id","")); const bool saved=service.configureReal(state.path(),assets.path(),"123e4567-e89b-42d3-a456-426614174000",""); QVERIFY2(saved,qPrintable(service.statusMessage())); QVERIFY(!service.simulationMode()); QCOMPARE(service.configuration().value("projectId").toString(),QString("123e4567-e89b-42d3-a456-426614174000")); service.useSimulation(); QVERIFY(service.simulationMode()); }
 void ownedConductorLifecycle(){ QTemporaryDir state,assets; QVERIFY(state.isValid()&&assets.isValid()); ExecutionService service; QVERIFY(service.configureReal(state.path(),assets.path(),"","")); QVERIFY(service.startConductor()); QVERIFY(service.conductorOwned()); QTRY_VERIFY_WITH_TIMEOUT(service.available(),4000); service.discoverProjects(); QTRY_VERIFY_WITH_TIMEOUT(service.statusMessage().contains("No LocalForge projects"),3000); QVERIFY(service.projects().isEmpty()); QVERIFY(!service.selectProject("123e4567-e89b-42d3-a456-426614174000")); service.stopOwnedConductor(); QVERIFY(!service.conductorOwned()); service.useSimulation(); }
};
QTEST_MAIN(ExecutionServiceTests)
#include "ExecutionServiceTests.moc"
