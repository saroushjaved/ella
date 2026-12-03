#include <QtTest>
#include "execution/ExecutionService.h"
#include <QTemporaryDir>
#include <QSettings>
#include <QDir>
#include <QProcess>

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
 void ownedConductorLifecycle(){ QTemporaryDir state,assets,settingsRoot; QVERIFY(state.isValid()&&assets.isValid()&&settingsRoot.isValid()); QCoreApplication::setOrganizationName("EllaTests"); QCoreApplication::setApplicationName("ExecutionServiceTests"); QSettings::setDefaultFormat(QSettings::IniFormat); QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,settingsRoot.path()); ExecutionService service; QVERIFY2(service.configureReal(state.path(),assets.path(),"",""),qPrintable(service.statusMessage())); QVERIFY(service.startConductor()); QVERIFY(service.conductorOwned()); QTRY_COMPARE_WITH_TIMEOUT(service.conductorState(),QString("running"),3000); QTRY_VERIFY_WITH_TIMEOUT(service.available(),4000); service.discoverProjects(); QTRY_VERIFY_WITH_TIMEOUT(service.statusMessage().contains("No LocalForge projects"),3000); QVERIFY(service.projects().isEmpty()); QVERIFY(!service.selectProject("123e4567-e89b-42d3-a456-426614174000")); service.stopOwnedConductor(); QVERIFY(!service.conductorOwned()); service.useSimulation(); }
 void realBoundarySnapshotRejectsStaleVersion(){
  QTemporaryDir state,assets,repository,settingsRoot; QVERIFY(state.isValid()&&assets.isValid()&&repository.isValid()&&settingsRoot.isValid());
  QCoreApplication::setOrganizationName("EllaTests"); QCoreApplication::setApplicationName("ExecutionServiceTests"); QSettings::setDefaultFormat(QSettings::IniFormat); QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,settingsRoot.path());
  const QString root=QDir(QCoreApplication::applicationDirPath()).absoluteFilePath("..");
  const QString python=qEnvironmentVariable("ELLA_FAKE_ENGINE_PYTHON"); QVERIFY(!python.isEmpty());
  QProcess seed; seed.setWorkingDirectory(root); seed.start(python,{"-I",QDir(root).filePath("engine/tests/integration/seed_ready_project.py"),"--state-root",state.path(),"--repository",QDir(repository.path()).filePath("project")});
  QVERIFY(seed.waitForFinished(30000)); QCOMPARE(seed.exitCode(),0); const QString projectId=QString::fromUtf8(seed.readAllStandardOutput()).trimmed(); QVERIFY(!projectId.isEmpty());
  ExecutionService service; QVERIFY2(service.configureReal(state.path(),assets.path(),projectId,""),qPrintable(service.statusMessage())); QVERIFY(service.startConductor()); QTRY_COMPARE_WITH_TIMEOUT(service.conductorState(),QString("running"),3000); QTRY_VERIFY_WITH_TIMEOUT(service.available(),5000);
  service.prepareRealRun(); QTRY_VERIFY_WITH_TIMEOUT(!service.projectSnapshot().isEmpty(),4000); QCOMPARE(service.projectSnapshot().value("projectId").toString(),projectId); QVERIFY(service.projectSnapshot().value("runAllowed").toBool()); const int version=service.projectSnapshot().value("version").toInt();
  QTest::qWait(2500); QVERIFY(!service.projectSnapshot().isEmpty()); QCOMPARE(service.projectSnapshot().value("version").toInt(),version);
  QProcess cancel; cancel.setWorkingDirectory(root); cancel.start(python,{"-I","-m","localforge","cancel","--state-root",state.path(),"--assets-root",assets.path(),"--no-start","--expected-version",QString::number(version),"--json",projectId});
  QVERIFY(cancel.waitForFinished(10000)); QCOMPARE(cancel.exitCode(),0);
  QTRY_VERIFY_WITH_TIMEOUT(service.projectSnapshot().isEmpty(),5000); QVERIFY2(service.available(),qPrintable(service.connectionState()+" — "+service.statusMessage())); QVERIFY2(service.statusMessage().contains("changed"),qPrintable(service.statusMessage()));
  service.startTask("Do not run invalidated authorization","success",true); QCOMPARE(service.taskState(),QString("failed")); QVERIFY(service.statusMessage().contains("Refresh project status"));
  service.stopOwnedConductor(); QVERIFY(!service.conductorOwned()); service.useSimulation();
 }
};
QTEST_MAIN(ExecutionServiceTests)
#include "ExecutionServiceTests.moc"
