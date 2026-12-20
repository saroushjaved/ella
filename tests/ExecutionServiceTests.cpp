#include <QtTest>
#include "execution/ExecutionService.h"
#include "database/DatabaseManager.h"
#include <QSqlQuery>
#include <QTemporaryDir>
#include <QSettings>
#include <QDir>
#include <QProcess>

class ExecutionServiceTests: public QObject {
 Q_OBJECT
 QTemporaryDir settings;
private slots:
 void initTestCase() {
  QVERIFY(settings.isValid());
  QCoreApplication::setOrganizationName("EllaTests");
  QCoreApplication::setApplicationName("ExecutionServiceTests");
  QSettings::setDefaultFormat(QSettings::IniFormat);
  QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, settings.path());
  qputenv("ELLA_APP_DATA_DIR", settings.path().toUtf8());
  QVERIFY(DatabaseManager::instance().initialize());
 }
 void historySurvivesRestartWithoutTaskText() {
  {
   ExecutionService service;
   QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000);
   service.startSimulation("PRIVATE test text","success");
   service.useSimulation(); // an active job may not be silently abandoned
   service.reconnect();
   QVERIFY(service.active());
   QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("succeeded"),4000);
  }
  ExecutionService service;
  QVERIFY(!service.history().isEmpty());
  QCOMPARE(service.history().first().toMap().value("state").toString(),QString("succeeded"));
  QVERIFY(!QJsonDocument::fromVariant(service.history()).toJson().contains("PRIVATE"));
 }
 void engineeringReviewIsLocalAndBounded() {
  ExecutionService service;
  const QString input="Vivado Design Timing Summary\nWNS(ns) TNS(ns) Failing Endpoints\n---\n -0.231 -3.456 4 202\n"
      "| Slice LUTs | 5 | 2000 | 0.25 |\nERROR: failed route\nimport QtQuick\nmodule fifo\n"
      "ENTITY core IS\n#include <iostream>\nfunction x = foo(a)\ncmake_minimum_required(VERSION 3.24)\n"
      "def test_example():\nVitis HLS\n";
  const auto review=service.reviewEngineeringText(input);
  for (const auto& label : {"Vivado", "Negative setup slack", "Utilization", "diagnostic", "Qt/QML",
                            "Verilog", "VHDL", "C/C++", "MATLAB", "CMake", "Python", "Vitis"})
    QVERIFY2(review.contains(label),qPrintable(review));
  QVERIFY(service.reviewEngineeringText(QString(262145,'x')).contains("262,144"));
  QVERIFY(!service.active());
 }
 void roundTripSuccess(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","success"); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("succeeded"),4000); QCOMPARE(service.progress(),100); QVERIFY(service.resultText().contains("completed")); }
 void cancellationAndRepeat(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","cancellation"); service.cancel(); service.cancel(); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("cancelled"),4000); }
 void timeoutAndDisconnect(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","timeout"); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("failed"),3000); QVERIFY(service.resultText().contains("timed out")); }
 void simulatedFailure(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","failure"); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("failed"),3000); QVERIFY(service.resultText().contains("simulated failure")); }
 void malformedResponse(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","malformed"); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("failed"),3000); QVERIFY(service.resultText().contains("malformed")); }
 void processDisconnect(){ ExecutionService service; QTRY_VERIFY_WITH_TIMEOUT(service.available(),3000); service.startSimulation("test","disconnect"); QTRY_COMPARE_WITH_TIMEOUT(service.taskState(),QString("failed"),3000); QVERIFY(service.resultText().contains("disconnected")); }
 void realModeRequiresExplicitConfiguration(){ qputenv("ELLA_ENGINE_MODE","real"); qunsetenv("ELLA_LOCALFORGE_STATE_ROOT"); qunsetenv("ELLA_LOCALFORGE_PROJECT_ID"); ExecutionService service; QVERIFY(!service.simulationMode()); QCOMPARE(service.connectionState(),QString("unavailable")); qputenv("ELLA_ENGINE_MODE","fake"); }
 void configurationValidationIsFailClosed(){ QTemporaryDir state,assets,settingsRoot; QVERIFY(state.isValid()&&assets.isValid()&&settingsRoot.isValid()); QCoreApplication::setOrganizationName("EllaTests"); QCoreApplication::setApplicationName("ExecutionServiceTests"); QSettings::setDefaultFormat(QSettings::IniFormat); QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,settingsRoot.path()); ExecutionService service; QVERIFY(!service.configureReal("relative",assets.path(),"bad-id","")); const bool saved=service.configureReal(state.path(),assets.path(),"123e4567-e89b-42d3-a456-426614174000",""); QVERIFY2(saved,qPrintable(service.statusMessage())); QVERIFY(!service.simulationMode()); QCOMPARE(service.configuration().value("projectId").toString(),QString("123e4567-e89b-42d3-a456-426614174000")); service.useSimulation(); QVERIFY(service.simulationMode()); }
 void ownedConductorLifecycle(){ QTemporaryDir state,assets,settingsRoot; QVERIFY(state.isValid()&&assets.isValid()&&settingsRoot.isValid()); QCoreApplication::setOrganizationName("EllaTests"); QCoreApplication::setApplicationName("ExecutionServiceTests"); QSettings::setDefaultFormat(QSettings::IniFormat); QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,settingsRoot.path()); ExecutionService service; QVERIFY2(service.configureReal(state.path(),assets.path(),"",""),qPrintable(service.statusMessage())); QVERIFY(service.startConductor()); QVERIFY(service.conductorOwned()); QTRY_COMPARE_WITH_TIMEOUT(service.conductorState(),QString("running"),3000); QTRY_VERIFY_WITH_TIMEOUT(service.available(),4000); service.discoverProjects(); QTRY_VERIFY_WITH_TIMEOUT(service.statusMessage().contains("No LocalForge projects"),3000); QVERIFY(service.projects().isEmpty()); QVERIFY(!service.selectProject("123e4567-e89b-42d3-a456-426614174000")); service.stopOwnedConductor(); QVERIFY(!service.conductorOwned()); service.useSimulation(); }
 void explicitDraftRequiresCurrentTaskAndConfirmation(){
  QTemporaryDir state,assets,repository;
  QVERIFY(state.isValid() && assets.isValid() && repository.isValid());
  QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, settings.path());
  auto env = QProcessEnvironment::systemEnvironment();
  for(const auto& key : env.keys()) if(key.startsWith("GIT_",Qt::CaseInsensitive))env.remove(key);
  env.insert("GIT_CONFIG_NOSYSTEM","1");
  env.insert("GIT_CONFIG_GLOBAL",settings.filePath("absent-git-config"));
  env.insert("GIT_TERMINAL_PROMPT","0");
  auto git = [&](const QStringList& args){
    QProcess p;
    p.setWorkingDirectory(repository.path());
    p.setProcessEnvironment(env);
    p.start(QStandardPaths::findExecutable("git"),args);
    if (!p.waitForFinished(10000) || p.exitCode()!=0)
        return QByteArray("failed ") + p.errorString().toUtf8() + " " + p.readAllStandardError();
    return p.readAllStandardOutput().trimmed();
  };
  QCOMPARE(git({"init","--quiet","--initial-branch=main"}),QByteArray());
  auto commit = [&]{return git({"-c","user.name=Fixture","-c","user.email=fixture@localhost",
                              "commit","--quiet","--allow-empty","-m","fixture"});};
  QCOMPARE(commit(),QByteArray());
  QSqlQuery q(DatabaseManager::instance().database());
  q.prepare("INSERT INTO projects(id,name,directory) VALUES('work','Demo',?)");
  q.addBindValue(repository.path());
  QVERIFY(q.exec());
  QVERIFY(q.exec("INSERT INTO personal_tasks(id,project_id,title,criteria,status) VALUES('selected','work','Offline demo','Review passage','todo')"));
  ExecutionService service;
  service.reviewTaskImport("selected");
  QCOMPARE(service.draftImport().value("state").toString(),QString("failed"));
  QVERIFY(service.configureReal(state.path(),assets.path(),"",""));
  QVERIFY(service.startConductor());
  QTRY_COMPARE_WITH_TIMEOUT(service.conductorState(),QString("running"),5000);
  QTRY_VERIFY_WITH_TIMEOUT(service.available(),6000);
  service.reviewTaskImport("selected");
  QCOMPARE(service.draftImport().value("state").toString(),QString("failed"));
  QVERIFY(q.exec("UPDATE workspace_state SET project_id='work'"));
  service.reviewTaskImport("selected");
  QTRY_VERIFY_WITH_TIMEOUT(service.draftImport().value("state").toString()!="reviewing",6000);
  QVERIFY2(service.draftImport().value("state")=="ready",qPrintable(service.draftImport().value("message").toString()));
  QCOMPARE(service.draftImport().value("head").toString(),QString::fromUtf8(git({"rev-parse","HEAD"})));
  QCOMPARE(git({"for-each-ref","refs/localforge"}),QByteArray());
  auto reviewId = [&]{return service.draftImport().value("reviewId").toString();};
  service.confirmTaskImport(reviewId(),false);
  QCOMPARE(service.draftImport().value("state").toString(),QString("failed"));
  service.reviewTaskImport("selected");
  QTRY_VERIFY_WITH_TIMEOUT(service.draftImport().value("state").toString()!="reviewing",6000);
  QVERIFY2(service.draftImport().value("state")=="ready",qPrintable(service.draftImport().value("message").toString()));
  QVERIFY(q.exec("UPDATE personal_tasks SET title='Current task'"));
  service.confirmTaskImport(reviewId(),true);
  QCOMPARE(service.draftImport().value("state").toString(),QString("failed"));
  service.reviewTaskImport("selected");
  QTRY_VERIFY_WITH_TIMEOUT(service.draftImport().value("state").toString()!="reviewing",6000);
  QVERIFY2(service.draftImport().value("state")=="ready",qPrintable(service.draftImport().value("message").toString()));
  QCOMPARE(commit(),QByteArray());
  service.confirmTaskImport(reviewId(),true);
  QTRY_COMPARE_WITH_TIMEOUT(service.draftImport().value("state").toString(),QString("failed"),6000);
  QCOMPARE(git({"for-each-ref","refs/localforge"}),QByteArray());
  QSignalSpy imported(&service, &ExecutionService::taskImported);
  service.reviewTaskImport("selected");
  QTRY_VERIFY_WITH_TIMEOUT(service.draftImport().value("state").toString()!="reviewing",6000);
  QVERIFY2(service.draftImport().value("state")=="ready",qPrintable(service.draftImport().value("message").toString()));
  const auto id = reviewId();
  const auto objective = service.draftImport().value("objective").toString();
  QVERIFY(objective.contains("Current task") && objective.contains("Review passage"));
  service.confirmTaskImport(id,true);
  service.confirmTaskImport(id,true);
  QTRY_VERIFY_WITH_TIMEOUT(service.draftImport().value("state").toString()!="saving",15000);
  QVERIFY2(service.draftImport().value("state")=="saved",qPrintable(service.draftImport().value("message").toString()));
  QCOMPARE(imported.count(),1);
  QCOMPARE(imported.first().first().toString(),id);
  QVERIFY(q.exec("SELECT forge_id FROM projects WHERE id='work'") && q.next());
  QCOMPARE(q.value(0).toString(),id);
  q.finish();
  QVERIFY(q.exec("SELECT count(*) FROM task_events WHERE event LIKE 'Linked LocalForge%'") && q.next());
  QCOMPARE(q.value(0).toInt(),1);
  q.finish();
  QCOMPARE(git({"for-each-ref","--format=%(refname)","refs/localforge"}),
           QByteArray("refs/localforge/")+QUuid(id).toString(QUuid::Id128).toUtf8()+"/integration");
  QVERIFY(service.configuration().value("projectId").toString().isEmpty());
  QVERIFY(!service.active());
  service.reviewTaskImport("selected");
  QCOMPARE(service.draftImport().value("state").toString(),QString("failed"));
  service.discoverProjects();
  QTRY_COMPARE_WITH_TIMEOUT(service.projects().size(),1,5000);
  QVERIFY(service.selectProject(id));
  QTRY_VERIFY_WITH_TIMEOUT(service.available(),5000);
  service.prepareRealRun();
  QTRY_VERIFY_WITH_TIMEOUT(!service.projectSnapshot().isEmpty(),5000);
  QVERIFY(service.matchesObjective(objective));
  QVERIFY(!service.projectSnapshot().value("runAllowed").toBool());
  QVERIFY(service.projectSnapshot().value("planAllowed").toBool());
  QVERIFY(!service.projectSnapshot().value("supervisorEnabled").toBool());
  service.stopOwnedConductor();
  service.useSimulation();
 }
 void realBoundarySnapshotRejectsStaleVersion(){
  QTemporaryDir state,assets,repository,settingsRoot; QVERIFY(state.isValid()&&assets.isValid()&&repository.isValid()&&settingsRoot.isValid());
  QCoreApplication::setOrganizationName("EllaTests"); QCoreApplication::setApplicationName("ExecutionServiceTests"); QSettings::setDefaultFormat(QSettings::IniFormat); QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,settingsRoot.path());
  const QString root=QDir(QCoreApplication::applicationDirPath()).absoluteFilePath("..");
  const QString python=qEnvironmentVariable("ELLA_FAKE_ENGINE_PYTHON"); QVERIFY(!python.isEmpty());
  QProcess seed; seed.setWorkingDirectory(root); seed.start(python,{"-I",QDir(root).filePath("engine/tests/integration/seed_ready_project.py"),"--state-root",state.path(),"--repository",QDir(repository.path()).filePath("project")});
  QVERIFY(seed.waitForFinished(30000)); QCOMPARE(seed.exitCode(),0); const QString projectId=QString::fromUtf8(seed.readAllStandardOutput()).trimmed(); QVERIFY(!projectId.isEmpty());
  ExecutionService service; QVERIFY2(service.configureReal(state.path(),assets.path(),projectId,""),qPrintable(service.statusMessage())); QVERIFY(service.startConductor()); QTRY_COMPARE_WITH_TIMEOUT(service.conductorState(),QString("running"),3000); QTRY_VERIFY_WITH_TIMEOUT(service.available(),5000);
  service.prepareRealRun(); QTRY_VERIFY_WITH_TIMEOUT(!service.projectSnapshot().isEmpty(),4000); QCOMPARE(service.projectSnapshot().value("projectId").toString(),projectId); QVERIFY(service.projectSnapshot().value("runAllowed").toBool()); const int version=service.projectSnapshot().value("version").toInt();
  QVERIFY(service.reviewText().contains("seed.py"));
  QVERIFY(service.reviewText().contains("pytest"));
  QVERIFY(service.telemetry().contains("0 of 1 tasks integrated"));
  QVERIFY(service.matchesObjective("Model-free boundary fixture"));
  QVERIFY(!service.matchesObjective("unrelated draft"));
  service.submitReview("unrelated draft", true);
  QVERIFY(!service.active());
  QVERIFY(service.statusMessage().contains("differs"));
  service.submitReview("Model-free boundary fixture", false);
  QVERIFY(!service.active());
  QVERIFY(service.statusMessage().contains("confirm"));
  QVERIFY(service.history().isEmpty());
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
