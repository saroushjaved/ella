#include <QtTest>
#include "execution/ExecutionService.h"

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
};
QTEST_MAIN(ExecutionServiceTests)
#include "ExecutionServiceTests.moc"
