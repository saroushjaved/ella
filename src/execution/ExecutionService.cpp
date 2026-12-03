#include "ExecutionService.h"
#include <QCoreApplication>
#include <QDir>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonArray>
#include <QFileInfo>
#include <QRegularExpression>
#include <QSettings>
#include <QUrl>

namespace { constexpr int MaxFrame = 65536; constexpr int TimeoutMs = 1800; constexpr int SnapshotWatchMs = 2000; }

ExecutionService::ExecutionService(QObject* parent): QObject(parent) {
    QSettings settings;
    const QString environmentMode=qEnvironmentVariable("ELLA_ENGINE_MODE");
    m_simulationMode = environmentMode.isEmpty() ? settings.value("execution/mode","simulation").toString() != "real" : environmentMode.compare("real",Qt::CaseInsensitive)!=0;
    m_stateRoot=qEnvironmentVariable("ELLA_LOCALFORGE_STATE_ROOT",settings.value("execution/stateRoot").toString());
    m_assetsRoot=qEnvironmentVariable("ELLA_LOCALFORGE_ASSETS_ROOT",settings.value("execution/assetsRoot").toString());
    m_projectId=qEnvironmentVariable("ELLA_LOCALFORGE_PROJECT_ID",settings.value("execution/projectId").toString());
    m_configFile=qEnvironmentVariable("ELLA_LOCALFORGE_CONFIG",settings.value("execution/configFile").toString());
    if (!m_simulationMode) m_status = "Connect to the configured LocalForge project.";
    m_process.setProcessChannelMode(QProcess::SeparateChannels);
    connect(&m_process,&QProcess::readyReadStandardOutput,this,&ExecutionService::readOutput);
    connect(&m_process,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),this,&ExecutionService::processFinished);
    connect(&m_conductor,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),this,[this](int code,QProcess::ExitStatus){m_conductorState=QString("stopped (%1)").arg(code);emit conductorStateChanged();QTimer::singleShot(100,this,&ExecutionService::restartEndpoint);});
    m_timeout.setSingleShot(true); connect(&m_timeout,&QTimer::timeout,this,&ExecutionService::timedOut);
    m_snapshotWatch.setInterval(SnapshotWatchMs); connect(&m_snapshotWatch,&QTimer::timeout,this,&ExecutionService::watchProjectSnapshot);
    ensureStarted();
}
ExecutionService::~ExecutionService(){
    if(m_process.state()!=QProcess::NotRunning){ send({{"protocol_version",1},{"request_id",nextId("shutdown")},{"type","shutdown"}}); m_process.closeWriteChannel(); if(!m_process.waitForFinished(500)){m_process.terminate(); if(!m_process.waitForFinished(500)) m_process.kill(); m_process.waitForFinished(500);} }
    if(m_conductor.state()!=QProcess::NotRunning){m_conductor.terminate();if(!m_conductor.waitForFinished(1500)){m_conductor.kill();m_conductor.waitForFinished(500);}}
}
QVariantMap ExecutionService::configuration() const { return {{"mode",m_simulationMode?"simulation":"real"},{"stateRoot",m_stateRoot},{"assetsRoot",m_assetsRoot},{"projectId",m_projectId},{"configFile",m_configFile}}; }
QString ExecutionService::nextId(const QString& p){ return p+"-"+QString::number(++m_counter); }
void ExecutionService::ensureStarted(){
    if(m_process.state()!=QProcess::NotRunning) return;
    QString root=QDir(QCoreApplication::applicationDirPath()).absoluteFilePath("..");
    QString python=qEnvironmentVariable("ELLA_ENGINE_PYTHON",qEnvironmentVariable("ELLA_FAKE_ENGINE_PYTHON",QDir(root).filePath("engine/.venv/Scripts/python.exe")));
    QStringList arguments={"-I","-m",m_simulationMode ? "localforge.integration.fake_engine" : "localforge.integration.real_engine"};
    if (!m_simulationMode) {
        if(m_stateRoot.isEmpty()){m_connection="unavailable";m_status="Configure a LocalForge state root in Settings.";emit connectionStateChanged();emit taskStateChanged();return;}
        arguments << "--state-root" << m_stateRoot;
        if(!m_projectId.isEmpty())arguments << "--project-id" << m_projectId;
    }
    m_process.setWorkingDirectory(root); m_process.start(python,arguments);
    if(!m_process.waitForStarted(1500)){m_connection="unavailable"; emit connectionStateChanged(); return;}
    send({{"protocol_version",1},{"request_id",nextId("hello")},{"type","hello"},{"client","ella-desktop"}}); m_timeout.start(TimeoutMs);
}
void ExecutionService::clearProjectSnapshot(){m_snapshotWatch.stop();m_snapshotWatchRequest=false;if(!m_projectSnapshot.isEmpty()){m_projectSnapshot.clear();emit projectSnapshotChanged();}}
void ExecutionService::restartEndpoint(){if(m_process.state()!=QProcess::NotRunning){m_process.kill();m_process.waitForFinished(500);}m_buffer.clear();m_activeId.clear();m_catalogRequestId.clear();m_snapshotRequestId.clear();clearProjectSnapshot();m_connection="starting";m_taskState="idle";emit connectionStateChanged();emit taskStateChanged();ensureStarted();}
bool ExecutionService::configureReal(const QString& stateRootValue,const QString& assetsRootValue,const QString& projectIdValue,const QString& configFileValue){
    auto local=[](const QString& value){QUrl url(value);return url.isLocalFile()?url.toLocalFile():value;};
    QFileInfo state(local(stateRootValue)),assets(local(assetsRootValue)),config(local(configFileValue));
    static const QRegularExpression uuid4("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$");
    if(!state.isDir()||!state.isAbsolute()){m_status="Choose an existing absolute LocalForge state folder.";emit taskStateChanged();return false;}
    if(!assets.isDir()||!assets.isAbsolute()){m_status="Choose an existing absolute LocalForge assets folder.";emit taskStateChanged();return false;}
    if(!projectIdValue.trimmed().isEmpty()&&!uuid4.match(projectIdValue.trimmed()).hasMatch()){m_status="Enter a UUIDv4 LocalForge project ID or leave it empty for discovery.";emit taskStateChanged();return false;}
    if(!configFileValue.trimmed().isEmpty()&&(!config.isFile()||!config.isAbsolute()||config.size()>1024*1024)){m_status="The optional LocalForge TOML file must exist and be at most 1 MiB.";emit taskStateChanged();return false;}
    m_stateRoot=state.absoluteFilePath();m_assetsRoot=assets.absoluteFilePath();m_projectId=projectIdValue.trimmed().toLower();m_configFile=configFileValue.trimmed().isEmpty()?QString():config.absoluteFilePath();m_simulationMode=false;m_projects.clear();emit projectsChanged();
    QSettings settings;settings.setValue("execution/mode","real");settings.setValue("execution/stateRoot",m_stateRoot);settings.setValue("execution/assetsRoot",m_assetsRoot);settings.setValue("execution/projectId",m_projectId);settings.setValue("execution/configFile",m_configFile);settings.sync();
    if(settings.status()!=QSettings::NoError){m_status="Could not save execution configuration.";emit taskStateChanged();return false;}emit configurationChanged();restartEndpoint();return true;
}
void ExecutionService::useSimulation(){m_simulationMode=true;QSettings().setValue("execution/mode","simulation");emit configurationChanged();restartEndpoint();}
void ExecutionService::reconnect(){restartEndpoint();}
bool ExecutionService::startConductor(){
    if(m_simulationMode||m_stateRoot.isEmpty()||m_assetsRoot.isEmpty()||m_conductor.state()!=QProcess::NotRunning){return false;}
    QString root=QDir(QCoreApplication::applicationDirPath()).absoluteFilePath("..");QString python=qEnvironmentVariable("ELLA_ENGINE_PYTHON",QDir(root).filePath("engine/.venv/Scripts/python.exe"));
    QStringList arguments={"-I","-m","localforge.conductor.server","--state-root",m_stateRoot,"--assets-root",m_assetsRoot,"--idle-seconds","300"};if(!m_configFile.isEmpty())arguments<<"--config"<<m_configFile;
    m_conductor.setWorkingDirectory(root);m_conductor.setStandardOutputFile(QProcess::nullDevice());m_conductor.setStandardErrorFile(QProcess::nullDevice());m_conductor.start(python,arguments);
    if(!m_conductor.waitForStarted(1500)){m_conductorState="failed to start";emit conductorStateChanged();return false;}m_conductorState="starting";emit conductorStateChanged();QTimer::singleShot(750,this,[this]{if(m_conductor.state()!=QProcess::NotRunning)m_conductorState="running";emit conductorStateChanged();restartEndpoint();});return true;
}
void ExecutionService::stopOwnedConductor(){if(m_conductor.state()==QProcess::NotRunning)return;m_conductor.terminate();if(!m_conductor.waitForFinished(1500)){m_conductor.kill();m_conductor.waitForFinished(500);}m_conductorState="stopped";emit conductorStateChanged();}
void ExecutionService::discoverProjects(){if(m_simulationMode||!available()||!m_catalogRequestId.isEmpty())return;m_catalogRequestId=nextId("projects");send({{"protocol_version",1},{"request_id",m_catalogRequestId},{"type","projects"}});m_timeout.start(TimeoutMs);}
bool ExecutionService::selectProject(const QString& projectId){
    QString selected=projectId.trimmed().toLower();bool found=false;for(const QVariant& item:m_projects){if(item.toMap().value("id").toString().toLower()==selected){found=true;break;}}
    if(!found){m_status="Select a project returned by the authenticated conductor.";emit taskStateChanged();return false;}
    m_projectId=selected;QSettings settings;settings.setValue("execution/projectId",m_projectId);settings.sync();if(settings.status()!=QSettings::NoError){m_status="Could not save the selected project.";emit taskStateChanged();return false;}emit configurationChanged();restartEndpoint();return true;
}
void ExecutionService::prepareRealRun(){if(m_simulationMode||!available()||m_projectId.isEmpty()||!m_snapshotRequestId.isEmpty()||active())return;m_snapshotWatchRequest=false;m_snapshotRequestId=nextId("prepare");send({{"protocol_version",1},{"request_id",m_snapshotRequestId},{"type","prepare"}});m_timeout.start(TimeoutMs);}
void ExecutionService::watchProjectSnapshot(){if(m_simulationMode||!available()||active()||m_projectSnapshot.isEmpty()||!m_snapshotRequestId.isEmpty())return;m_snapshotWatchRequest=true;m_snapshotRequestId=nextId("watch");send({{"protocol_version",1},{"request_id",m_snapshotRequestId},{"type","prepare"}});m_timeout.start(TimeoutMs);}
void ExecutionService::send(const QJsonObject& value){ QByteArray data=QJsonDocument(value).toJson(QJsonDocument::Compact); if(data.size()+1>MaxFrame){failOnce("Request exceeds the protocol limit.");return;} data.append('\n'); m_process.write(data); }
void ExecutionService::startSimulation(const QString& task,const QString& scenario){
    startTask(task, scenario, true);
}
void ExecutionService::startTask(const QString& task,const QString& scenario,bool confirmed){
    if(!available()||active()) return; QString clean=task.trimmed(); if(clean.isEmpty()||clean.size()>4096){setTaskState("failed","Enter a task between 1 and 4096 characters.");return;}
    if(!m_simulationMode&&(!confirmed||m_projectSnapshot.isEmpty()||!m_projectSnapshot.value("runAllowed").toBool())){setTaskState("failed","Refresh project status and explicitly confirm this version before running.");return;}
    m_activeId=nextId("task"); m_progress=0;m_lastSequence=0;m_result.clear(); emit progressChanged(); setTaskState("running",m_simulationMode?"Simulation starting…":"Submitting version-bound LocalForge run…");
    QJsonObject request{{"protocol_version",1},{"request_id",m_activeId},{"type","start"},{"task",clean},{"scenario",scenario},{"confirmed",confirmed}};if(!m_simulationMode)request.insert("expected_project_version",m_projectSnapshot.value("version").toInt());send(request);if(!m_simulationMode)clearProjectSnapshot();m_timeout.start(TimeoutMs);
}
void ExecutionService::cancel(){ if(!active()||m_activeId.isEmpty()) return; setTaskState("cancelling","Cancellation requested…"); send({{"protocol_version",1},{"request_id",nextId("cancel")},{"type","cancel"},{"target_request_id",m_activeId}}); m_timeout.start(TimeoutMs); }
void ExecutionService::readOutput(){
    m_buffer+=m_process.readAllStandardOutput(); if(m_buffer.size()>MaxFrame&&!m_buffer.contains('\n')){failOnce("Engine sent an oversized message.");m_process.kill();return;}
    while(true){int end=m_buffer.indexOf('\n');if(end<0)break; QByteArray frame=m_buffer.left(end);m_buffer.remove(0,end+1);if(frame.size()+1>MaxFrame){failOnce("Engine sent an oversized message.");continue;}QJsonParseError error;auto doc=QJsonDocument::fromJson(frame,&error);if(error.error!=QJsonParseError::NoError||!doc.isObject()){failOnce("Engine sent a malformed message.");m_process.kill();return;}handle(doc.object());}
}
void ExecutionService::handle(const QJsonObject& o){
    if(o.value("protocol_version").toInt()!=1||!o.value("request_id").isString()||!o.value("type").isString()){failOnce("Engine protocol mismatch.");return;} QString type=o.value("type").toString(),rid=o.value("request_id").toString();
    if(type=="hello"){m_timeout.stop();m_connection=o.value("engine_available").isBool()&&!o.value("engine_available").toBool()?"unavailable":"available";if(m_connection=="unavailable")m_status="Configured LocalForge conductor or project is unavailable.";emit connectionStateChanged();emit taskStateChanged();return;}
    if(type=="projects"){
        if(rid!=m_catalogRequestId){m_status="Engine project catalogue correlation failed.";emit taskStateChanged();return;}m_catalogRequestId.clear();
        m_timeout.stop();QVariantList discovered;const QJsonArray values=o.value("projects").toArray();if(values.size()>100){m_status="Engine project catalogue exceeded its bound.";emit taskStateChanged();return;}
        static const QRegularExpression uuid4("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$");
        for(const QJsonValue& value:values){QJsonObject project=value.toObject();QString id=project.value("id").toString(),status=project.value("status").toString(),profile=project.value("profile").toString();if(!uuid4.match(id).hasMatch()||status.size()>32||profile.size()>32)continue;discovered.append(QVariantMap{{"id",id},{"status",status},{"version",project.value("version").toInt()},{"profile",profile},{"updatedAt",project.value("updated_at").toString()},{"label",id+" · "+status+" · "+profile}});}m_projects=discovered;emit projectsChanged();m_status=discovered.isEmpty()?"No LocalForge projects were found.":QString("Found %1 LocalForge project(s).").arg(discovered.size());emit taskStateChanged();return;
    }
    if(type=="project_snapshot"){
        if(rid!=m_snapshotRequestId){m_status="Project status snapshot correlation failed.";emit taskStateChanged();return;}const bool watched=m_snapshotWatchRequest;m_snapshotWatchRequest=false;m_snapshotRequestId.clear();m_timeout.stop();QString projectId=o.value("project_id").toString().toLower(),status=o.value("project_status").toString();int version=o.value("project_version").toInt(-1);const bool runAllowed=o.value("run_allowed").toBool();if(projectId!=m_projectId||version<0||status.size()>32){clearProjectSnapshot();m_status="Engine returned an invalid project status snapshot.";emit taskStateChanged();return;}if(watched&&!m_projectSnapshot.isEmpty()){if(version!=m_projectSnapshot.value("version").toInt()||status!=m_projectSnapshot.value("status").toString()||runAllowed!=m_projectSnapshot.value("runAllowed").toBool()){clearProjectSnapshot();m_status="Project state changed. Refresh status and confirm again.";emit taskStateChanged();}return;}m_projectSnapshot={{"projectId",projectId},{"status",status},{"version",version},{"runAllowed",runAllowed},{"tasks",o.value("tasks").toObject().toVariantMap()}};emit projectSnapshotChanged();if(runAllowed)m_snapshotWatch.start();m_status=QString("Project %1 is %2 at version %3.").arg(projectId,status).arg(version);emit taskStateChanged();return;
    }
    if(type=="failure"&&rid==m_catalogRequestId){m_timeout.stop();m_catalogRequestId.clear();m_status=o.value("message").toString("Project discovery failed.");emit taskStateChanged();return;}
    if(type=="failure"&&rid==m_snapshotRequestId){const bool watched=m_snapshotWatchRequest;m_timeout.stop();m_snapshotRequestId.clear();clearProjectSnapshot();m_status=watched?"Project status watch failed. Refresh status and confirm again.":o.value("message").toString("Project status refresh failed.");emit taskStateChanged();return;}
    if(type=="cancel_ack") return; if(rid!=m_activeId){ if(type!="shutdown_ack") failOnce("Engine response correlation failed.");return;} if(!active()) return;
    m_timeout.start(TimeoutMs);
    if(type=="accepted"){m_status=m_simulationMode?"Simulation accepted.":"LocalForge run accepted.";emit taskStateChanged();}
    else if(type=="progress"){int seq=o.value("sequence").toInt(),pct=o.value("percent").toInt();if(seq<=m_lastSequence||pct<m_progress||pct>100){failOnce("Engine progress ordering failed.");return;}m_lastSequence=seq;m_progress=pct;m_status=o.value("message").toString();emit progressChanged();emit taskStateChanged();}
    else if(type=="success"){m_timeout.stop();m_progress=100;m_result=o.value("result").toObject().value("summary").toString();emit progressChanged();setTaskState("succeeded",m_simulationMode?"Simulation completed.":"LocalForge project completed.");}
    else if(type=="failure"){m_timeout.stop();m_result=o.value("message").toString();if(!m_simulationMode)clearProjectSnapshot();setTaskState("failed",m_simulationMode?"Simulation failed.":"LocalForge request failed. Refresh status before retrying.");}
    else if(type=="cancelled"){m_timeout.stop();m_result=o.value("message").toString();setTaskState("cancelled",m_simulationMode?"Simulation cancelled.":"LocalForge project cancelled.");}
    else failOnce("Engine sent an unexpected message.");
}
void ExecutionService::setTaskState(const QString&s,const QString&m){m_taskState=s;if(!m.isEmpty())m_status=m;emit taskStateChanged();}
void ExecutionService::failOnce(const QString&m){if(active()){m_timeout.stop();m_result=m;setTaskState("failed",m);}else if(m_connection!="available"){m_connection="unavailable";emit connectionStateChanged();}}
void ExecutionService::timedOut(){if(!m_catalogRequestId.isEmpty()){m_catalogRequestId.clear();m_status="Project discovery timed out.";emit taskStateChanged();return;}if(!m_snapshotRequestId.isEmpty()){const bool watched=m_snapshotWatchRequest;m_snapshotRequestId.clear();clearProjectSnapshot();m_status=watched?"Project status watch timed out. Refresh status and confirm again.":"Project status refresh timed out.";emit taskStateChanged();return;}failOnce(m_activeId.isEmpty()?"Engine handshake timed out.":"Simulation timed out waiting for the engine.");}
void ExecutionService::processFinished(int,QProcess::ExitStatus){m_connection="unavailable";clearProjectSnapshot();emit connectionStateChanged();if(active())failOnce("Engine disconnected before a terminal result.");}
