#include "ExecutionService.h"
#include "EngineeringReview.h"
#include "database/DatabaseManager.h"
#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDateTime>
#include <QUuid>
#include <QDir>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonArray>
#include <QFileInfo>
#include <QRegularExpression>
#include <QSettings>
#include <QSqlQuery>
#include <QUrl>

namespace {
constexpr int MaxFrame = 65536;
constexpr int SnapshotWatchMs = 2000;
QString digest(const QString& value) {
    return QString::fromLatin1(QCryptographicHash::hash(value.toUtf8(), QCryptographicHash::Sha256).toHex());
}
}

ExecutionService::ExecutionService(QObject* parent): QObject(parent) {
    QSettings settings;
    const QString environmentMode=qEnvironmentVariable("ELLA_ENGINE_MODE");
    m_simulationMode = environmentMode.isEmpty() ? settings.value("execution/mode","simulation").toString() != "real" : environmentMode.compare("real",Qt::CaseInsensitive)!=0;
    m_stateRoot=qEnvironmentVariable("ELLA_LOCALFORGE_STATE_ROOT",settings.value("execution/stateRoot").toString());
    m_assetsRoot=qEnvironmentVariable("ELLA_LOCALFORGE_ASSETS_ROOT",settings.value("execution/assetsRoot").toString());
    m_projectId=qEnvironmentVariable("ELLA_LOCALFORGE_PROJECT_ID",settings.value("execution/projectId").toString());
    m_configFile=qEnvironmentVariable("ELLA_LOCALFORGE_CONFIG",settings.value("execution/configFile").toString());
    if (!m_simulationMode) m_status = "Connect to the configured LocalForge project.";
    loadHistory();
    m_importTimer.setSingleShot(true);
    connect(&m_importTimer, &QTimer::timeout, this, [this] {
        endImport("failed", "Draft review expired or LocalForge did not respond.");
    });
    m_process.setProcessChannelMode(QProcess::SeparateChannels);
    m_process.setStandardErrorFile(QProcess::nullDevice());
    connect(&m_process,&QProcess::readyReadStandardOutput,this,&ExecutionService::readOutput);
    connect(&m_process,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),this,&ExecutionService::processFinished);
    connect(&m_conductor,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),this,[this](int code,QProcess::ExitStatus){m_conductorState=QString("stopped (%1)").arg(code);emit conductorStateChanged();QTimer::singleShot(100,this,&ExecutionService::restartEndpoint);});
    m_timeout.setSingleShot(true); connect(&m_timeout,&QTimer::timeout,this,&ExecutionService::timedOut);
    m_snapshotWatch.setInterval(SnapshotWatchMs); connect(&m_snapshotWatch,&QTimer::timeout,this,&ExecutionService::watchProjectSnapshot);
    ensureStarted();
}
ExecutionService::~ExecutionService(){
    if (m_importProcess) {
        m_importProcess->disconnect(this);
        m_importProcess->closeWriteChannel();
        if (!m_importProcess->waitForFinished(1000)) {
            m_importProcess->kill();
            m_importProcess->waitForFinished(500);
        }
    }
    if(m_process.state()!=QProcess::NotRunning){ send({{"protocol_version",1},{"request_id",nextId("shutdown")},{"type","shutdown"}}); m_process.closeWriteChannel(); if(!m_process.waitForFinished(500)){m_process.terminate(); if(!m_process.waitForFinished(500)) m_process.kill(); m_process.waitForFinished(500);} }
    stopConductor();
}
void ExecutionService::stopConductor() {
    if (!conductorOwned()) return;
    m_conductor.closeWriteChannel();
    if (!m_conductor.waitForFinished(5000)) {
        m_conductor.kill();
        m_conductor.waitForFinished(1000);
    }
    m_conductorState = conductorOwned() ? "stopping" : "stopped";
    emit conductorStateChanged();
}

QVariantMap ExecutionService::importSource(const QString& taskId) const {
    if (active() || m_simulationMode || !available() || taskId.isEmpty() || m_stateRoot.isEmpty()) return {};
    QSqlQuery source(DatabaseManager::instance().database());
    source.prepare(R"(SELECT p.id,p.name,p.directory,t.title,t.criteria FROM personal_tasks t
        JOIN projects p ON p.id=t.project_id JOIN workspace_state w ON w.project_id=p.id
        WHERE p.archived=0 AND p.id!='personal' AND p.forge_id='' AND t.id=? AND t.removed=0
          AND t.status IN ('todo','doing') AND (t.dependency IS NULL OR EXISTS(
            SELECT 1 FROM personal_tasks d WHERE d.id=t.dependency AND d.project_id=p.id AND d.removed=0 AND d.status='done'))
          AND NOT EXISTS(SELECT 1 FROM personal_tasks c WHERE c.parent=t.id AND c.removed=0 AND c.status!='done'))");
    source.addBindValue(taskId);
    if (!source.exec() || !source.next()) return {};
    const auto project = source.value(1).toString();
    const auto repository = source.value(2).toString();
    const auto title = source.value(3).toString().trimmed();
    const auto criteria = source.value(4).toString().trimmed();
    static const QRegularExpression hidden(R"([\p{Cf}\x00-\x08\x0b-\x1f\x7f])");
    if (title.isEmpty() || title.size()>512 || criteria.size()>1500 || !QDir::isAbsolutePath(repository)
        || hidden.match(project + title + criteria + repository + m_stateRoot).hasMatch()) return {};
    const auto objective = criteria.isEmpty() ? title : title + "\n\nAcceptance criteria\n" + criteria;
    return {{"taskId", taskId}, {"localProjectId", source.value(0)}, {"project", project},
            {"repository", repository}, {"stateRoot", m_stateRoot}, {"objective", objective}};
}

void ExecutionService::reviewTaskImport(const QString& taskId) {
    if (importSaving()) return;
    discardTaskImport();
    m_importSource = importSource(taskId);
    if (m_importSource.isEmpty()) {
        endImport("failed", "Connect LocalForge, select an unlinked project with a local repository and choose an open task with completed prerequisites.");
        return;
    }
    const QString id = QUuid::createUuid().toString(QUuid::WithoutBraces);
    m_draftImport = m_importSource;
    m_draftImport.insert("state", "reviewing");
    m_draftImport.insert("reviewId", id);
    m_draftImport.insert("message", "Checking the local Git commit and LocalForge connection…");
    auto* helper = new QProcess(this);
    m_importProcess = helper;
    helper->setStandardErrorFile(QProcess::nullDevice());
    const QDir root(QDir(QCoreApplication::applicationDirPath()).absoluteFilePath(".."));
    helper->setWorkingDirectory(root.absolutePath());
    const auto program = qEnvironmentVariable("ELLA_ENGINE_PYTHON", root.filePath("engine/.venv/Scripts/python.exe"));
    connect(helper, &QProcess::readyReadStandardOutput, this, &ExecutionService::readImportReply);
    connect(helper, &QProcess::errorOccurred, this, [this] {
        endImport("failed", "The LocalForge import utility could not complete the request.");
    });
    connect(helper, &QProcess::finished, this, [this] {
        endImport("failed", "The LocalForge import utility closed without a valid receipt.");
    });
    m_importTimer.start(35000);
    helper->start(program, {"-I", "-m", "localforge.integration.draft_import"});
    if (helper != m_importProcess) return;
    QJsonObject json{{"reviewId", id}};
    for (const auto& key : {"repository", "stateRoot", "objective"})
        json.insert(key, m_importSource.value(key).toString());
    const auto frame = QJsonDocument(json).toJson(QJsonDocument::Compact) + '\n';
    if (frame.size() > 16384 || helper->write(frame) != frame.size()) {
        endImport("failed", "Could not send the bounded draft review.");
        return;
    }
    emit draftImportChanged();
}

void ExecutionService::confirmTaskImport(const QString& reviewId, bool confirmed) {
    if (importSaving()) return;
    if (!confirmed || !m_importProcess || m_draftImport.value("state") != "ready" ||
        reviewId.isEmpty() || m_draftImport.value("reviewId") != reviewId ||
        importSource(m_importSource.value("taskId").toString()) != m_importSource) {
        endImport("failed", "Review the current task and explicitly confirm the new draft and project link.");
        return;
    }
    // Preserve the operation UUID before sending approval. Even a lost reply
    // can be reconciled using the authenticated catalog and the task timeline.
    QSqlQuery log(DatabaseManager::instance().database());
    log.prepare("INSERT INTO task_events(task_id,event) VALUES(?,?)");
    log.addBindValue(m_importSource.value("taskId"));
    log.addBindValue("Approved LocalForge draft " + reviewId);
    if (!log.exec()) {
        endImport("failed", "The task timeline could not be saved. Review again after checking the library.");
        return;
    }
    m_draftImport.insert("state", "saving");
    m_draftImport.insert("message", "Waiting for a verified LocalForge draft receipt…");
    m_importTimer.start(95000);
    const auto frame = QJsonDocument(QJsonObject{{"reviewId", reviewId}, {"confirmed", true}})
                           .toJson(QJsonDocument::Compact) + '\n';
    if (m_importProcess->write(frame) != frame.size()) {
        endImport("failed", "Could not confirm the draft.");
        return;
    }
    m_importProcess->closeWriteChannel();
    emit draftImportChanged();
}

void ExecutionService::readImportReply() {
    if (!m_importProcess) return;
    m_importBuffer += m_importProcess->readAllStandardOutput();
    if (m_importBuffer.size() > 512) {
        endImport("failed", "The draft response exceeded its size limit.");
        return;
    }
    if (!m_importBuffer.contains('\n')) return;
    const auto reply = QJsonDocument::fromJson(m_importBuffer).object();
    m_importBuffer.clear();
    const auto id = m_draftImport.value("reviewId").toString();
    if (id.isEmpty() || reply.value("reviewId") != id) {
        endImport("failed", "Check that the repository is a clean, committed local Git worktree outside LocalForge state and the conductor is connected.");
        return;
    }
    if (reply.value("state") == "ready" && m_draftImport.value("state") == "reviewing") {
        static const QRegularExpression sha(R"(^[0-9a-f]{40}(?:[0-9a-f]{24})?$)");
        if (!sha.match(reply.value("head").toString()).hasMatch()) {
            endImport("failed", "The Git commit could not be verified.");
            return;
        }
        m_draftImport.insert("state", "ready");
        m_draftImport.insert("head", reply.value("head").toString());
        auto compact = id;
        compact.remove('-');
        m_draftImport.insert("message", "Approval creates a Python CLI draft and refs/localforge/" + compact +
            "/integration in this trusted, clean repository and links this workspace. Planning and running require separate review. Supervisor access stays off.");
        m_importTimer.start(180000);
        emit draftImportChanged();
        return;
    }
    if (reply.value("state") != "saved" || !importSaving()) {
        endImport("failed", "LocalForge returned an unexpected draft response.");
        return;
    }
    const auto task = m_importSource.value("taskId").toString();
    auto db = DatabaseManager::instance().database();
    if (!db.transaction()) {
        endImport("failed", "Draft created. The library is busy and the workspace link could not be saved.");
        return;
    }
    QSqlQuery link(db), log(db);
    link.prepare("UPDATE projects SET forge_id=? WHERE id=? AND archived=0 AND forge_id='' AND directory=?");
    link.addBindValue(id);
    link.addBindValue(m_importSource.value("localProjectId"));
    link.addBindValue(m_importSource.value("repository"));
    log.prepare("INSERT INTO task_events(task_id,event) VALUES(?,?)");
    log.addBindValue(task);
    log.addBindValue("Linked LocalForge draft " + id);
    if (importSource(task) != m_importSource || !link.exec() || link.numRowsAffected() != 1 ||
            !log.exec() || !db.commit()) {
        db.rollback();
        endImport("failed", "Draft created. The task or workspace changed and the link could not be saved.");
        return;
    }
    endImport("saved", "Linked LocalForge draft " + id + ". Select it in Settings and review planning separately.");
    emit taskImported(id);
}

void ExecutionService::discardTaskImport() {
    if (!importSaving()) endImport("idle", {});
}

void ExecutionService::endImport(const QString& state, const QString& message) {
    m_importTimer.stop();
    if (m_importProcess) {
        auto* old = m_importProcess;
        m_importProcess = nullptr;
        old->disconnect(this);
        old->closeWriteChannel();
        if (old->state()==QProcess::NotRunning) old->deleteLater();
        else {
            connect(old, &QProcess::finished, old, &QObject::deleteLater);
            if (state != "saved") old->kill();
        }
    }
    const auto id = m_draftImport.value("reviewId").toString();
    const bool unresolved = importSaving() && state == "failed";
    m_importSource.clear();
    m_importBuffer.clear();
    m_draftImport = {{"state", state}, {"message", unresolved
        ? message + " Check the LocalForge catalog for " + id + " before retrying." : message}};
    if (state == "saved" || unresolved) m_draftImport.insert("projectId", id);
    emit draftImportChanged();
}

void ExecutionService::loadHistory() {
    // Keep only redacted desktop observations. The conductor owns durable
    // execution truth. A previous observer can never be assumed still running.
    m_historyKey = "execution/history/" + (m_simulationMode ? "simulation"
        : digest(m_stateRoot + "/" + m_projectId));
    const auto stored = QSettings().value(m_historyKey).toByteArray();
    m_history = QJsonDocument::fromJson(stored).array().toVariantList().mid(0, 40);
    for (auto& entry : m_history) {
        auto item = entry.toMap();
        if (item.value("state") == "running") item.insert("state", "interrupted");
        entry = item;
    }
}

void ExecutionService::recordState(const QString& state) {
    if (m_recordId.isEmpty()) return;
    QVariantMap record{{"id", m_recordId}, {"action", m_action}, {"state", state},
                       {"version", m_version}, {"operation", m_operation},
                       {"time", QDateTime::currentDateTimeUtc().toString(Qt::ISODate)}};
    if (!m_history.isEmpty() && m_history.first().toMap().value("id") == m_recordId)
        m_history.removeFirst();
    m_history.prepend(record);
    while (m_history.size() > 40) m_history.removeLast();
    QSettings settings;
    settings.setValue(m_historyKey, QJsonDocument::fromVariant(m_history).toJson(QJsonDocument::Compact));
    settings.sync();
    if (settings.status()!=QSettings::NoError)
        m_status += " Could not save desktop history.";
    if (state != "running") m_recordId.clear();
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
    m_helloId=nextId("hello");
    send({{"protocol_version",1},{"request_id",m_helloId},{"type","hello"},{"client","ella-desktop"}}); m_timeout.start(timeoutMs());
}
void ExecutionService::clearProjectSnapshot(){m_snapshotWatch.stop();m_snapshotWatchRequest=false;if(!m_projectSnapshot.isEmpty()){m_projectSnapshot.clear();emit projectSnapshotChanged();}}
void ExecutionService::restartEndpoint(){
    if (active()) return;
    m_timeout.stop();
    if(m_process.state()!=QProcess::NotRunning){m_process.kill();m_process.waitForFinished(500);}
    m_buffer.clear();m_activeId.clear();m_catalogRequestId.clear();m_snapshotRequestId.clear();
    clearProjectSnapshot();
    m_review.clear(); m_telemetry.clear(); m_result.clear(); m_progress=0; emit progressChanged();
    m_projects.clear(); emit projectsChanged();
    loadHistory();
    m_connection="starting";m_taskState="idle";m_status="Connecting…";
    emit connectionStateChanged();emit taskStateChanged();ensureStarted();
}
bool ExecutionService::configureReal(const QString& stateRootValue,const QString& assetsRootValue,const QString& projectIdValue,const QString& configFileValue){
    if (active() || conductorOwned() || importSaving()) {
        m_status = "Finish the active operation and stop the owned conductor before reconfiguring.";
        emit taskStateChanged();
        return false;
    }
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
void ExecutionService::useSimulation(){
    if (active() || importSaving()) return;
    discardTaskImport();
    stopConductor();
    m_simulationMode=true;QSettings().setValue("execution/mode","simulation");emit configurationChanged();restartEndpoint();
}
void ExecutionService::reconnect(){restartEndpoint();}
bool ExecutionService::startConductor(){
    if(active()||m_simulationMode||m_stateRoot.isEmpty()||m_assetsRoot.isEmpty()||m_conductor.state()!=QProcess::NotRunning){return false;}
    QString root=QDir(QCoreApplication::applicationDirPath()).absoluteFilePath("..");QString python=qEnvironmentVariable("ELLA_ENGINE_PYTHON",QDir(root).filePath("engine/.venv/Scripts/python.exe"));
    QStringList arguments={"-I","-m","localforge.conductor.server","--state-root",m_stateRoot,"--assets-root",m_assetsRoot,"--idle-seconds","300"};if(!m_configFile.isEmpty())arguments<<"--config"<<m_configFile;
    arguments << "--owned-stdin";
    m_conductor.setWorkingDirectory(root);m_conductor.setStandardOutputFile(QProcess::nullDevice());m_conductor.setStandardErrorFile(QProcess::nullDevice());m_conductor.start(python,arguments);
    if(!m_conductor.waitForStarted(1500)){m_conductorState="failed to start";emit conductorStateChanged();return false;}
    m_conductorState="starting";
    emit conductorStateChanged();
    QTimer::singleShot(750, this, [this] {
        if (m_conductor.state()==QProcess::NotRunning) return;
        m_conductorState="running";
        emit conductorStateChanged();
        if (!available()) restartEndpoint();
    });
    return true;
}
void ExecutionService::stopOwnedConductor(){if(!active() && !importSaving()) stopConductor();}
void ExecutionService::discoverProjects(){
    if(active()||m_simulationMode||!available()||!m_catalogRequestId.isEmpty()||!m_snapshotRequestId.isEmpty())return;
    m_projects.clear(); emit projectsChanged();
    clearProjectSnapshot();
    m_catalogRequestId=nextId("projects");
    send({{"protocol_version",1},{"request_id",m_catalogRequestId},{"type","projects"}});
    m_timeout.start(timeoutMs());
}
bool ExecutionService::selectProject(const QString& projectId){
    if (active() || m_simulationMode || !available()) return false;
    QString selected=projectId.trimmed().toLower();bool found=false;for(const QVariant& item:m_projects){if(item.toMap().value("id").toString().toLower()==selected){found=true;break;}}
    if(!found){m_status="Select a project returned by the authenticated conductor.";emit taskStateChanged();return false;}
    m_projectId=selected;QSettings settings;settings.setValue("execution/projectId",m_projectId);settings.sync();if(settings.status()!=QSettings::NoError){m_status="Could not save the selected project.";emit taskStateChanged();return false;}emit configurationChanged();restartEndpoint();return true;
}
void ExecutionService::prepareRealRun() {
    if (m_simulationMode || !available() || m_projectId.isEmpty() || active()
            || !m_snapshotRequestId.isEmpty() || !m_catalogRequestId.isEmpty()) return;
    clearProjectSnapshot();
    m_review.clear(); m_telemetry.clear();
    m_status = "Refreshing the selected project…";
    emit taskStateChanged();
    watchProjectSnapshot();
}

void ExecutionService::watchProjectSnapshot() {
    if (m_simulationMode || !available() || active() || !m_snapshotRequestId.isEmpty()
            || !m_catalogRequestId.isEmpty()) return;
    m_snapshotWatchRequest = !m_projectSnapshot.isEmpty();
    m_snapshotRequestId = nextId(m_snapshotWatchRequest ? "watch" : "prepare");
    send({{"protocol_version",1},{"request_id",m_snapshotRequestId},{"type","prepare"},{"review",true}});
    m_timeout.start(timeoutMs());
}

void ExecutionService::receiveSnapshot(const QJsonObject& o, const QString& rid) {
    if (rid.isEmpty() || rid != m_snapshotRequestId) return;
    const bool watched = m_snapshotWatchRequest;
    m_snapshotWatchRequest = false;
    m_snapshotRequestId.clear();
    if (active()) return;
    m_timeout.stop();
    const auto project = o.value("project_id").toString().toLower();
    const auto status = o.value("project_status").toString();
    const int version = o.value("project_version").toInt(-1);
    const bool run = o.value("run_allowed").toBool(), plan = o.value("plan_allowed").toBool();
    const bool observe = o.value("observe_allowed").toBool(), recover = o.value("recover_allowed").toBool();
    const auto review = o.value("review").toString(), telemetry = o.value("telemetry").toString();
    const auto objective = o.value("objective_sha256").toString();
    static const QRegularExpression sha256("^[a-f0-9]{64}$");
    static const QStringList states{"draft","ready","running","verifying","pausing","paused","succeeded","failed","cancelled"};
    if (project != m_projectId || version < 0 || !states.contains(status)
            || int(run)+int(plan)+int(observe)+int(recover)>1
            || (run && status!="ready" && status!="paused") || (plan && status!="draft")
            || (recover && status!="running" && status!="verifying" && status!="pausing")
            || !o.value("supervisor_enabled").isBool() || !sha256.match(objective).hasMatch()
            || review.isEmpty() || review.size()>42000 || telemetry.isEmpty() || telemetry.size()>12000) {
        clearProjectSnapshot();
        m_status="Invalid LocalForge review. Reconnect to an updated conductor.";
        emit taskStateChanged();
        return;
    }
    QVariantMap snapshot{{"projectId",project},{"status",status},{"version",version},
                         {"runAllowed",run},{"planAllowed",plan},{"observeAllowed",observe},
                         {"recoverAllowed",recover},{"objectiveDigest",objective},
                         {"supervisorEnabled",o.value("supervisor_enabled").toBool()},
                         {"tasks",o.value("tasks").toObject().toVariantMap()}};
    if (watched) {
        if (snapshot != m_projectSnapshot || review != m_review) {
            clearProjectSnapshot();
            m_review.clear(); m_telemetry.clear();
            m_status="Project state changed. Refresh status and confirm again.";
            emit taskStateChanged();
        }
        return;
    }
    m_projectSnapshot=snapshot; m_review=review; m_telemetry=telemetry;
    if (run || plan || recover) m_snapshotWatch.start();
    m_status=QString("Project %1 is %2 at version %3.").arg(project,status).arg(version);
    emit projectSnapshotChanged();
    emit taskStateChanged();
}

QString ExecutionService::reviewEngineeringText(const QString& text) const {
    return EngineeringReview::inspect(text);
}

bool ExecutionService::matchesObjective(const QString& text) const {
    return !text.trimmed().isEmpty()
        && digest(text.trimmed()) == m_projectSnapshot.value("objectiveDigest").toString();
}

void ExecutionService::send(const QJsonObject& value) {
    QByteArray data=QJsonDocument(value).toJson(QJsonDocument::Compact);
    if (data.size()+1>MaxFrame) { failOnce("Request exceeds the protocol limit."); return; }
    data.append('\n');
    if (m_process.write(data) != data.size()) failOnce("Could not send a request to LocalForge.");
}

void ExecutionService::startSimulation(const QString& task, const QString& scenario) {
    if (m_simulationMode) startTask(task, scenario, true);
}

void ExecutionService::startTask(const QString& task, const QString& scenario, bool confirmed) {
    begin("start", task, scenario, confirmed);
}

void ExecutionService::submitReview(const QString& draft, bool confirmed) {
    if (m_simulationMode || active()) return;
    if (!draft.isEmpty() && !matchesObjective(draft)) {
        setTaskState("failed", "The draft differs from the selected LocalForge objective.");
        return;
    }
    const auto action = m_projectSnapshot.value("planAllowed").toBool() ? "plan"
                      : m_projectSnapshot.value("recoverAllowed").toBool() ? "recover" : "start";
    begin(action, "Reviewed LocalForge project", "success", confirmed);
}

void ExecutionService::observe() {
    if (!m_simulationMode) begin("observe", {}, {}, false);
}

void ExecutionService::begin(const QString& action, const QString& task, const QString& scenario, bool confirmed) {
    if (!available() || active() || importSaving() || !m_catalogRequestId.isEmpty()) return;
    QString clean = task.trimmed();
    if (action=="start" && (clean.isEmpty() || clean.size()>4096)) {
        setTaskState("failed","Enter a task between 1 and 4096 characters.");
        return;
    }
    const QString flag = action=="start" ? "runAllowed" : action + "Allowed";
    if (!m_simulationMode && ((!confirmed && action!="observe")
                           || !m_projectSnapshot.value(flag).toBool())) {
        setTaskState("failed", "Refresh project status and explicitly confirm this version before running.");
        return;
    }
    m_action=action;
    if (!m_simulationMode && action=="start")
        m_action = m_projectSnapshot.value("status")=="paused" ? "resume" : "run";
    m_version=m_projectSnapshot.value("version",-1).toInt();
    m_activeId=nextId("task");
    m_recordId=QUuid::createUuid().toString(QUuid::WithoutBraces);
    m_operation.clear(); m_stopId.clear();
    m_progress=0; m_lastSequence=0; m_result.clear();
    emit progressChanged();
    QJsonObject request{{"protocol_version",1},{"request_id",m_activeId},{"type",action}};
    if (action=="start") {
        request.insert("task",m_simulationMode ? clean : QString("Reviewed LocalForge project"));
        request.insert("scenario",m_simulationMode ? scenario : QString("success"));
    }
    if (action!="observe") request.insert("confirmed",confirmed);
    if (!m_simulationMode) {
        request.insert("expected_project_version",m_version);
        clearProjectSnapshot();
    }
    m_timeout.start(timeoutMs());
    setTaskState("running",m_simulationMode?"Simulation starting…":"Waiting for LocalForge…");
    send(request);
}

void ExecutionService::pause(){ if (!m_simulationMode) requestStop("pause"); }
void ExecutionService::cancel(){ requestStop("cancel"); }

void ExecutionService::requestStop(const QString& kind) {
    if (m_taskState!="running" || m_activeId.isEmpty()) return;
    m_stopId=nextId(kind);
    setTaskState(kind=="pause"?"pausing":"cancelling", "Waiting for the engine to stop…");
    send({{"protocol_version",1},{"request_id",m_stopId},{"type",kind},{"target_request_id",m_activeId}});
    m_timeout.start(timeoutMs());
}

void ExecutionService::readOutput() {
    m_buffer+=m_process.readAllStandardOutput();
    while(!m_buffer.isEmpty()) {
        const int end=m_buffer.indexOf('\n');
        if ((end<0 ? m_buffer.size() : end)>=MaxFrame) {
            failOnce("Engine sent an oversized message.");
            m_process.kill();
            return;
        }
        if (end<0) return;
        const auto frame=m_buffer.left(end);
        m_buffer.remove(0,end+1);
        QJsonParseError error;
        auto doc=QJsonDocument::fromJson(frame,&error);
        if (error.error!=QJsonParseError::NoError || !doc.isObject()) {
            failOnce("Engine sent a malformed message.");
            m_process.kill();
            return;
        }
        handle(doc.object());
    }
}

void ExecutionService::handle(const QJsonObject& o) {
    if (o.value("protocol_version").toInt()!=1 || !o.value("request_id").isString() || !o.value("type").isString()) {
        failOnce("Engine protocol mismatch.");
        return;
    }
    QString type=o.value("type").toString(),rid=o.value("request_id").toString();
    if (type=="hello") {
        if (rid.isEmpty() || rid!=m_helloId || o.value("simulation").toBool(!m_simulationMode)!=m_simulationMode) {
            failOnce("Invalid LocalForge handshake.");
            return;
        }
        m_helloId.clear(); m_timeout.stop();
        const bool ready=m_simulationMode || (o.value("engine_available").toBool()
                      && o.value("capabilities").toArray().contains("review"));
        m_connection=ready?"available":"unavailable";
        if (!ready) m_status="Configured LocalForge conductor or project is unavailable.";
        else if (!active()) m_status=m_simulationMode?"Simulation ready.":"LocalForge connected.";
        emit connectionStateChanged();emit taskStateChanged();return;
    }
    if(type=="projects"){
        if(rid!=m_catalogRequestId){m_status="Engine project catalogue correlation failed.";emit taskStateChanged();return;}m_catalogRequestId.clear();
        m_timeout.stop();QVariantList discovered;const QJsonArray values=o.value("projects").toArray();if(values.size()>100){m_status="Engine project catalogue exceeded its bound.";emit taskStateChanged();return;}
        static const QRegularExpression uuid4("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$");
        for(const QJsonValue& value:values){QJsonObject project=value.toObject();QString id=project.value("id").toString(),status=project.value("status").toString(),profile=project.value("profile").toString();if(!uuid4.match(id).hasMatch()||status.size()>32||profile.size()>32)continue;discovered.append(QVariantMap{{"id",id},{"status",status},{"version",project.value("version").toInt()},{"profile",profile},{"updatedAt",project.value("updated_at").toString()},{"label",id+" · "+status+" · "+profile}});}m_projects=discovered;emit projectsChanged();m_status=discovered.isEmpty()?"No LocalForge projects were found.":QString("Found %1 LocalForge project(s).").arg(discovered.size());emit taskStateChanged();return;
    }
    if (type=="project_snapshot") { receiveSnapshot(o, rid); return; }
    if(type=="failure" && !rid.isEmpty() && rid==m_catalogRequestId) {
        m_timeout.stop();m_catalogRequestId.clear();
        m_status=o.value("message").toString("Project discovery failed.");
        emit taskStateChanged();return;
    }
    if(type=="failure" && !rid.isEmpty() && rid==m_snapshotRequestId) {
        const bool watched=m_snapshotWatchRequest;
        m_snapshotRequestId.clear();clearProjectSnapshot();
        if (active()) return;
        m_timeout.stop();
        m_status=watched?"Project status watch failed. Refresh status and confirm again."
                        :o.value("message").toString("Project status refresh failed.");
        emit taskStateChanged();return;
    }
    if (type=="cancel_ack" || type=="pause_ack") {
        if (!active() || rid!=m_stopId || o.value("target_request_id").toString()!=m_activeId) return;
        m_stopId.clear();
        if (!o.value("accepted").toBool()) {
            setTaskState("running","Stop request was declined. The operation may still be running.");
        }
        return;
    }
    if (!active()) return;
    if (rid!=m_activeId) { failOnce("Engine response correlation failed.");return; }
    m_timeout.start(timeoutMs());
    if (type=="accepted") {
        if (!m_simulationMode) {
            const auto op=QUuid(o.value("operation_id").toString());
            if (op.isNull() || op.version()!=QUuid::Random) {
                failOnce("LocalForge did not supply a valid operation receipt.");
                return;
            }
            m_operation=op.toString(QUuid::WithoutBraces);
            recordState("running");
        }
        if (m_taskState=="running")
            m_status=m_simulationMode?"Simulation accepted.":"LocalForge operation accepted.";
        emit taskStateChanged();
        return;
    }
    if (!m_simulationMode && o.contains("telemetry")) m_telemetry=o.value("telemetry").toString().left(12000);
    if (type=="progress") {
        const int seq=o.value("sequence").toInt(), pct=o.value("percent").toInt(-1);
        if (seq<=m_lastSequence || pct<m_progress || pct>=100) {
            failOnce("Engine progress ordering failed.");return;
        }
        m_lastSequence=seq;
        if (pct!=m_progress) {m_progress=pct; emit progressChanged();}
        if (m_taskState=="running") m_status=o.value("message").toString();
        emit taskStateChanged();
        return;
    }
    m_timeout.stop();
    if (type=="success") {
        const auto result=o.value("result").toObject();
        if (!m_simulationMode && (m_operation.isEmpty() || result.value("project_id").toString()!=m_projectId
                || m_action=="plan" || !o.contains("telemetry"))) {
            failOnce("Missing LocalForge completion evidence.");
            return;
        }
        m_progress=100;
        m_result=result.value("summary").toString();
        emit progressChanged();
        setTaskState("succeeded",m_simulationMode?"Simulation completed.":"LocalForge project completed.");
    } else if (type=="failure") {
        m_result=o.value("message").toString();
        if (!m_simulationMode) m_result+=" ("+o.value("code").toString()+")";
        setTaskState("failed",m_simulationMode?"Simulation failed.":"LocalForge operation failed. Refresh before retrying.");
    } else if (type=="cancelled" || (!m_simulationMode && (type=="paused" || type=="planned"))) {
        m_result=o.value("message").toString();
        setTaskState(type,m_simulationMode?"Simulation cancelled.":"Refresh the project to review its current state.");
    } else failOnce("Engine sent an unexpected message.");
}

void ExecutionService::setTaskState(const QString& state, const QString& message) {
    m_taskState=state;
    if (!message.isEmpty()) m_status=message;
    if (state=="running" || !active()) recordState(state);
    emit taskStateChanged();
}

void ExecutionService::failOnce(const QString& message) {
    m_timeout.stop();
    clearProjectSnapshot();
    if(active()) {
        m_result=message;
        setTaskState("failed",message);
    } else if(m_connection!="available") {
        m_connection="unavailable";m_status=message;
        emit connectionStateChanged();emit taskStateChanged();
    }
}

void ExecutionService::timedOut() {
    if (!m_catalogRequestId.isEmpty()) {
        m_catalogRequestId.clear();m_status="Project discovery timed out.";emit taskStateChanged();return;
    }
    if (!active() && !m_snapshotRequestId.isEmpty()) {
        m_snapshotRequestId.clear();clearProjectSnapshot();
        m_status="Project status refresh timed out. Refresh and confirm again.";
        emit taskStateChanged();return;
    }
    failOnce(!active()?"Engine handshake timed out.":m_simulationMode?"Simulation timed out waiting for the engine."
            :"LocalForge timed out. Work may continue. Reconnect to inspect status.");
    // End only the observer. Never infer that a timeout stopped the job.
    m_process.kill();
}

void ExecutionService::processFinished(int,QProcess::ExitStatus) {
    m_timeout.stop();
    m_connection="unavailable";
    m_snapshotRequestId.clear();m_catalogRequestId.clear();m_helloId.clear();
    clearProjectSnapshot();
    emit connectionStateChanged();
    if(active()) failOnce(m_simulationMode ? "Engine disconnected before a terminal result."
                         : "LocalForge disconnected. Work may continue. Reconnect to inspect status.");
}
