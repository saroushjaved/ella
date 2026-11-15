#include "ExecutionService.h"
#include <QCoreApplication>
#include <QDir>
#include <QJsonDocument>
#include <QJsonObject>

namespace { constexpr int MaxFrame = 65536; constexpr int TimeoutMs = 1800; }

ExecutionService::ExecutionService(QObject* parent): QObject(parent) {
    m_simulationMode = qEnvironmentVariable("ELLA_ENGINE_MODE").compare("real", Qt::CaseInsensitive) != 0;
    if (!m_simulationMode) m_status = "Connect to the configured LocalForge project.";
    m_process.setProcessChannelMode(QProcess::SeparateChannels);
    connect(&m_process,&QProcess::readyReadStandardOutput,this,&ExecutionService::readOutput);
    connect(&m_process,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),this,&ExecutionService::processFinished);
    m_timeout.setSingleShot(true); connect(&m_timeout,&QTimer::timeout,this,&ExecutionService::timedOut);
    ensureStarted();
}
ExecutionService::~ExecutionService(){
    if(m_process.state()!=QProcess::NotRunning){ send({{"protocol_version",1},{"request_id",nextId("shutdown")},{"type","shutdown"}}); m_process.closeWriteChannel(); if(!m_process.waitForFinished(500)){m_process.terminate(); if(!m_process.waitForFinished(500)) m_process.kill(); m_process.waitForFinished(500);} }
}
QString ExecutionService::nextId(const QString& p){ return p+"-"+QString::number(++m_counter); }
void ExecutionService::ensureStarted(){
    if(m_process.state()!=QProcess::NotRunning) return;
    QString root=QDir(QCoreApplication::applicationDirPath()).absoluteFilePath("..");
    QString python=qEnvironmentVariable("ELLA_ENGINE_PYTHON",qEnvironmentVariable("ELLA_FAKE_ENGINE_PYTHON",QDir(root).filePath("engine/.venv/Scripts/python.exe")));
    QStringList arguments={"-I","-m",m_simulationMode ? "localforge.integration.fake_engine" : "localforge.integration.real_engine"};
    if (!m_simulationMode) {
        const QString stateRoot=qEnvironmentVariable("ELLA_LOCALFORGE_STATE_ROOT"), projectId=qEnvironmentVariable("ELLA_LOCALFORGE_PROJECT_ID");
        if(stateRoot.isEmpty()||projectId.isEmpty()){m_connection="unavailable";m_status="Real mode requires ELLA_LOCALFORGE_STATE_ROOT and ELLA_LOCALFORGE_PROJECT_ID.";emit connectionStateChanged();emit taskStateChanged();return;}
        arguments << "--state-root" << stateRoot << "--project-id" << projectId;
    }
    m_process.setWorkingDirectory(root); m_process.start(python,arguments);
    if(!m_process.waitForStarted(1500)){m_connection="unavailable"; emit connectionStateChanged(); return;}
    send({{"protocol_version",1},{"request_id",nextId("hello")},{"type","hello"},{"client","ella-desktop"}}); m_timeout.start(TimeoutMs);
}
void ExecutionService::send(const QJsonObject& value){ QByteArray data=QJsonDocument(value).toJson(QJsonDocument::Compact); if(data.size()+1>MaxFrame){failOnce("Request exceeds the protocol limit.");return;} data.append('\n'); m_process.write(data); }
void ExecutionService::startSimulation(const QString& task,const QString& scenario){
    startTask(task, scenario, true);
}
void ExecutionService::startTask(const QString& task,const QString& scenario,bool confirmed){
    if(!available()||active()) return; QString clean=task.trimmed(); if(clean.isEmpty()||clean.size()>4096){setTaskState("failed","Enter a task between 1 and 4096 characters.");return;}
    m_activeId=nextId("task"); m_progress=0;m_lastSequence=0;m_result.clear(); emit progressChanged(); setTaskState("running","Simulation starting…");
    send({{"protocol_version",1},{"request_id",m_activeId},{"type","start"},{"task",clean},{"scenario",scenario},{"confirmed",confirmed}}); m_timeout.start(TimeoutMs);
}
void ExecutionService::cancel(){ if(!active()||m_activeId.isEmpty()) return; setTaskState("cancelling","Cancellation requested…"); send({{"protocol_version",1},{"request_id",nextId("cancel")},{"type","cancel"},{"target_request_id",m_activeId}}); m_timeout.start(TimeoutMs); }
void ExecutionService::readOutput(){
    m_buffer+=m_process.readAllStandardOutput(); if(m_buffer.size()>MaxFrame&&!m_buffer.contains('\n')){failOnce("Engine sent an oversized message.");m_process.kill();return;}
    while(true){int end=m_buffer.indexOf('\n');if(end<0)break; QByteArray frame=m_buffer.left(end);m_buffer.remove(0,end+1);if(frame.size()+1>MaxFrame){failOnce("Engine sent an oversized message.");continue;}QJsonParseError error;auto doc=QJsonDocument::fromJson(frame,&error);if(error.error!=QJsonParseError::NoError||!doc.isObject()){failOnce("Engine sent a malformed message.");m_process.kill();return;}handle(doc.object());}
}
void ExecutionService::handle(const QJsonObject& o){
    if(o.value("protocol_version").toInt()!=1||!o.value("request_id").isString()||!o.value("type").isString()){failOnce("Engine protocol mismatch.");return;} QString type=o.value("type").toString(),rid=o.value("request_id").toString();
    if(type=="hello"){m_timeout.stop();m_connection=o.value("engine_available").isBool()&&!o.value("engine_available").toBool()?"unavailable":"available";if(m_connection=="unavailable")m_status="Configured LocalForge conductor or project is unavailable.";emit connectionStateChanged();emit taskStateChanged();return;} if(type=="cancel_ack") return; if(rid!=m_activeId){ if(type!="shutdown_ack") failOnce("Engine response correlation failed.");return;} if(!active()) return;
    m_timeout.start(TimeoutMs);
    if(type=="accepted"){m_status="Simulation accepted.";emit taskStateChanged();}
    else if(type=="progress"){int seq=o.value("sequence").toInt(),pct=o.value("percent").toInt();if(seq<=m_lastSequence||pct<m_progress||pct>100){failOnce("Engine progress ordering failed.");return;}m_lastSequence=seq;m_progress=pct;m_status=o.value("message").toString();emit progressChanged();emit taskStateChanged();}
    else if(type=="success"){m_timeout.stop();m_progress=100;m_result=o.value("result").toObject().value("summary").toString();emit progressChanged();setTaskState("succeeded","Simulation completed.");}
    else if(type=="failure"){m_timeout.stop();m_result=o.value("message").toString();setTaskState("failed","Simulation failed.");}
    else if(type=="cancelled"){m_timeout.stop();m_result=o.value("message").toString();setTaskState("cancelled","Simulation cancelled.");}
    else failOnce("Engine sent an unexpected message.");
}
void ExecutionService::setTaskState(const QString&s,const QString&m){m_taskState=s;if(!m.isEmpty())m_status=m;emit taskStateChanged();}
void ExecutionService::failOnce(const QString&m){if(active()){m_timeout.stop();m_result=m;setTaskState("failed",m);}else if(m_connection!="available"){m_connection="unavailable";emit connectionStateChanged();}}
void ExecutionService::timedOut(){failOnce(m_activeId.isEmpty()?"Engine handshake timed out.":"Simulation timed out waiting for the engine.");}
void ExecutionService::processFinished(int,QProcess::ExitStatus){m_connection="unavailable";emit connectionStateChanged();if(active())failOnce("Engine disconnected before a terminal result.");}
