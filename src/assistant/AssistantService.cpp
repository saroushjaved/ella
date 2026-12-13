#include "AssistantService.h"

#include <QCoreApplication>
#include <QDir>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRegularExpression>
#include <QProcessEnvironment>
#include <QSettings>
#include <QUrl>
#include <QFileInfo>
#include <QTcpServer>
#include <QUuid>
#include "core/SecureStorage.h"

namespace {
constexpr int MaxFrame = 65536, MaxPrompt = 8192, MaxAnswer = 16384;

int deadlineMs(const char* variable, int fallback)
{
    bool ok = false;
    const int value = qEnvironmentVariableIntValue(variable, &ok);
    return ok && value > 0 && value <= 3600000 ? value : fallback;
}

int qwenGpuLayers()
{
    bool configured = false;
    const int layers = qEnvironmentVariableIntValue("ELLA_QWEN_GPU_LAYERS", &configured);
    if (configured) return qBound(0, layers, 33);

    // One local RTX 5060. Reserve space for its desktop and the model's KV cache.
    QProcess probe;
    const auto systemRoot = qEnvironmentVariable("SystemRoot");
    if (systemRoot.isEmpty()) return 0;
    probe.start(QDir(systemRoot).filePath("System32/nvidia-smi.exe"),
                {"--id=0", "--query-gpu=memory.free", "--format=csv,noheader,nounits"});
    if (!probe.waitForFinished(1000) || probe.exitCode() != 0) {
        probe.kill();
        return 0;
    }
    const int freeMiB = probe.readAllStandardOutput().trimmed().toInt();
    if (freeMiB >= 6144) return 33;
    if (freeMiB >= 4608) return 24;
    return 0;
}
}

AssistantService::AssistantService(QObject* parent):QObject(parent) {
    QSettings settings;m_mode=qEnvironmentVariable("ELLA_ASSISTANT_MODE",settings.value("assistant/mode","simulation").toString());
    m_baseUrl=qEnvironmentVariable("ELLA_ASSISTANT_BASE_URL",settings.value("assistant/baseUrl",m_baseUrl).toString());
    m_model=qEnvironmentVariable("ELLA_ASSISTANT_MODEL",settings.value("assistant/model",m_model).toString());m_cloudKeyEncrypted=settings.value("assistant/cloudKey").toString();
    if (m_mode == "hybrid" && !settings.value("assistant/astraQuestionDraftConsent", false).toBool())
        m_mode = "simulation";
    if (!QStringList{"simulation", "local", "cloud", "hybrid", "managed"}.contains(m_mode))
        m_mode = "simulation";
    if (m_mode == "managed" || m_mode == "hybrid")
        m_model = "Qwen3.5-9B-Q4_K_M";
    connect(&m_worker, qOverload<int, QProcess::ExitStatus>(&QProcess::finished), this,
            [this] {
        if (m_mode != "hybrid" && m_mode != "managed") return;
        if (m_connection == "stopping") return;
        m_connection = "unavailable";
        m_status = "Local Qwen stopped. Reconnect the provider in Settings.";
        if (active()) fail(m_status);
        emit connectionStateChanged();
        emit requestStateChanged();
        m_process.kill();
    });
    m_process.setProcessChannelMode(QProcess::SeparateChannels);
    connect(&m_process,&QProcess::readyReadStandardOutput,this,&AssistantService::readOutput);
    connect(&m_process,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),this,&AssistantService::processFinished);
    m_timeout.setSingleShot(true);connect(&m_timeout,&QTimer::timeout,this,&AssistantService::timedOut);
    m_overallTimeout.setSingleShot(true);
    connect(&m_overallTimeout, &QTimer::timeout, this, &AssistantService::timedOut);
    ensureStarted();
}
QVariantMap AssistantService::configuration()const{return {{"mode",m_mode},{"workerDevice",m_workerDevice},{"baseUrl",m_mode=="local"?m_baseUrl:QString()},{"model",m_model},{"cloudCredentialStored",!m_cloudKeyEncrypted.isEmpty()}};}
AssistantService::~AssistantService(){
    m_restartAfterTimeout = false;
    m_connection = "stopping";
    stopWorker();
    if(m_process.state()==QProcess::NotRunning)return;
    send({{"protocol_version",1},{"request_id",nextId("shutdown")},{"type","shutdown"}});m_process.closeWriteChannel();
    if(!m_process.waitForFinished(500)){m_process.terminate();if(!m_process.waitForFinished(500))m_process.kill();m_process.waitForFinished(500);}
}
QString AssistantService::nextId(const QString& prefix){return prefix+"-"+QString::number(++m_counter);}
void AssistantService::ensureStarted(){
    if(m_process.state()!=QProcess::NotRunning)return;
    const QString root=QDir(QCoreApplication::applicationDirPath()).absoluteFilePath("..");
    const QString python=qEnvironmentVariable("ELLA_ASSISTANT_PYTHON",qEnvironmentVariable("ELLA_FAKE_ENGINE_PYTHON",QDir(root).filePath("engine/.venv/Scripts/python.exe")));
    QStringList arguments={"-I","-m",m_mode=="simulation"?"localforge.integration.fake_assistant":"localforge.integration.assistant_engine"};
    QProcessEnvironment environment=QProcessEnvironment::systemEnvironment();
    environment.remove("ELLA_ASSISTANT_API_KEY");
    environment.remove("ELLA_WORKER_TOKEN");
    if (m_mode != "simulation") {
        const QString provider = m_mode == "managed" ? "local" : m_mode;
        arguments << "--provider" << provider << "--model" << m_model;
        if (m_mode == "hybrid" || m_mode == "managed") {
            if (!startWorker(root, environment, arguments)) {
                m_connection = "unavailable";
                emit connectionStateChanged();
                emit requestStateChanged();
                return;
            }
        } else if (m_mode == "local") {
            arguments << "--base-url" << m_baseUrl;
        } else {
            QString error;
            const QString key = SecureStorage::unprotect(m_cloudKeyEncrypted, &error);
            if (!error.isEmpty() || key.isEmpty()) {
                m_connection = "unavailable";
                m_status = "Cloud assistant credential is unavailable.";
                emit connectionStateChanged();
                emit requestStateChanged();
                return;
            }
            environment.insert("ELLA_ASSISTANT_API_KEY", key);
        }
    }
    m_process.setProcessEnvironment(environment);m_process.setWorkingDirectory(root);m_process.start(python,arguments);
    if(!m_process.waitForStarted(1500)){stopWorker();m_connection="unavailable";m_status="Assistant engine could not start.";emit connectionStateChanged();emit requestStateChanged();return;}
    m_handshakeId = nextId("hello");
    send({{"protocol_version",1},{"request_id",m_handshakeId},{"type","hello"},{"client","ella-desktop"}});
    m_timeout.start(deadlineMs("ELLA_ASSISTANT_HANDSHAKE_MS", 15000));
}
bool AssistantService::startWorker(const QString& root, QProcessEnvironment& environment,
                                   QStringList& arguments)
{
    const QDir runtime(QDir(root).filePath("tools/local-ai"));
    const QString server = runtime.filePath("b13171/llama-server.exe");
    const QString weights = runtime.filePath("Qwen3.5-9B-Q4_K_M.gguf");
    if (!QFileInfo(server).isFile() || QFileInfo(weights).size() != 5680522464LL) {
        m_status = "The Qwen runtime or model is missing or incomplete.";
        return false;
    }
    QTcpServer probe;
    if (!probe.listen(QHostAddress::LocalHost, 0)) {
        m_status = "Could not allocate a local Qwen port.";
        return false;
    }
    const QString port = QString::number(probe.serverPort());
    const QString token = QUuid::createUuid().toString(QUuid::WithoutBraces);
    QProcessEnvironment workerEnvironment = environment;
    workerEnvironment.insert("LLAMA_API_KEY", token);
    workerEnvironment.remove("OPENAI_API_KEY");
    workerEnvironment.remove("CODEX_API_KEY");
    m_worker.setProcessEnvironment(workerEnvironment);
    m_worker.setWorkingDirectory(runtime.absolutePath());
    m_worker.setStandardOutputFile(QProcess::nullDevice());
    m_worker.setStandardErrorFile(QProcess::nullDevice());
    probe.close();
    const int layers = qwenGpuLayers();
    m_workerDevice = layers == 0 ? "CPU" : QString("GPU · %1/33 layers").arg(layers);
    emit configurationChanged();
    m_worker.start(server, {"--host", "127.0.0.1", "--port", port, "--model", weights,
                            "--alias", m_model, "--ctx-size", "16384", "--parallel", "1",
                            "--device", layers > 0 ? "Vulkan0" : "none",
                            "--gpu-layers", QString::number(layers), "--threads", "8",
                            "--batch-size", "256", "--ubatch-size", "128",
                            "--reasoning", "off", "--no-webui", "--no-warmup", "--log-disable"});
    if (!m_worker.waitForStarted(2500)) {
        m_status = "Qwen server could not start.";
        return false;
    }
    environment.insert("ELLA_WORKER_TOKEN", token);
    arguments << "--base-url" << "http://127.0.0.1:" + port + "/v1";
    return true;
}

void AssistantService::stopWorker()
{
    if (m_worker.state() == QProcess::NotRunning) return;
    const QSignalBlocker blocker(&m_worker);
    m_worker.kill();
    m_worker.waitForFinished(2000);
}

bool AssistantService::configureManaged(bool hybrid)
{
    if (active()) return false;
    const QString mode = hybrid ? "hybrid" : "managed";
    QSettings settings;
    settings.setValue("assistant/astraQuestionDraftConsent", hybrid);
    settings.setValue("assistant/mode", mode);
    settings.setValue("assistant/model", "Qwen3.5-9B-Q4_K_M");
    settings.sync();
    if (settings.status() != QSettings::NoError) {
        m_status = "Could not save the Qwen configuration.";
        emit requestStateChanged();
        return false;
    }
    m_mode = mode;
    m_model = "Qwen3.5-9B-Q4_K_M";
    emit configurationChanged();
    reconnect();
    return m_connection != "unavailable";
}

bool AssistantService::configureLocal(const QString& baseUrl,const QString& model){
    const QUrl url(baseUrl.trimmed());const QString host=url.host().toLower();
    if((url.scheme()!="http"&&url.scheme()!="https")||(host!="127.0.0.1"&&host!="localhost"&&host!="::1")||!url.userInfo().isEmpty()||url.hasQuery()||url.hasFragment()||model.trimmed().isEmpty()||model.size()>256){m_status="Choose a loopback HTTP(S) endpoint and model.";emit requestStateChanged();return false;}
    m_mode="local";m_baseUrl=url.toString(QUrl::RemoveQuery|QUrl::RemoveFragment);m_model=model.trimmed();QSettings settings;settings.setValue("assistant/astraQuestionDraftConsent",false);settings.setValue("assistant/mode",m_mode);settings.setValue("assistant/baseUrl",m_baseUrl);settings.setValue("assistant/model",m_model);settings.sync();if(settings.status()!=QSettings::NoError){m_status="Could not save assistant configuration.";emit requestStateChanged();return false;}emit configurationChanged();reconnect();return true;
}
bool AssistantService::configureCloud(const QString& model,const QString& apiKey){
    if(model.trimmed().isEmpty()||model.size()>256||apiKey.isEmpty()||apiKey.size()>4096||apiKey.contains('\r')||apiKey.contains('\n')){m_status="Enter a valid cloud model and API key.";emit requestStateChanged();return false;}
    QString error;const QString encrypted=SecureStorage::protect(apiKey,&error);if(!error.isEmpty()||encrypted.isEmpty()){m_status="Could not protect the cloud credential.";emit requestStateChanged();return false;}
    m_mode="cloud";m_model=model.trimmed();m_cloudKeyEncrypted=encrypted;QSettings settings;settings.setValue("assistant/astraQuestionDraftConsent",false);settings.setValue("assistant/mode",m_mode);settings.setValue("assistant/model",m_model);settings.setValue("assistant/cloudKey",m_cloudKeyEncrypted);settings.sync();if(settings.status()!=QSettings::NoError){m_status="Could not save assistant configuration.";emit requestStateChanged();return false;}emit configurationChanged();reconnect();return true;
}
void AssistantService::useSimulation()
{
    m_mode = "simulation";
    QSettings settings;
    settings.setValue("assistant/astraQuestionDraftConsent", false);
    settings.setValue("assistant/mode", m_mode);
    emit configurationChanged();
    reconnect();
}
void AssistantService::reconnect(){
    stopWorker();
    m_restartAfterTimeout = false;
    if(m_process.state()!=QProcess::NotRunning){m_process.kill();m_process.waitForFinished(500);}m_timeout.stop();m_overallTimeout.stop();m_buffer.clear();m_activeId.clear();m_contextIds.clear();m_connection="starting";m_state="idle";m_status="Restarting assistant.";emit connectionStateChanged();emit requestStateChanged();ensureStarted();
}
void AssistantService::send(const QJsonObject& value){
    QByteArray data=QJsonDocument(value).toJson(QJsonDocument::Compact);if(data.size()+1>MaxFrame){fail("Assistant request exceeds the protocol limit.");return;}data.append('\n');m_process.write(data);
}
bool AssistantService::sendPrompt(const QString& prompt,const QVariantList& contexts,const QVariantList& memories,const QString& scenario){
    return sendTurn(prompt, contexts, memories, {}, scenario);
}

bool AssistantService::sendTurn(const QString& prompt, const QVariantList& contexts, const QVariantList& memories,
                                const QVariantMap& options, const QString& scenario)
{
    if (!available() || active()) return false;
    const QString clean = prompt.trimmed();
    const QString intent = options.value("intent").toString();
    if (!options.isEmpty() && (!m_turnOptionsSupported
        || (intent != "chat" && intent != "library")
        || (intent == "library") != !contexts.isEmpty())) {
        m_status = "The assistant endpoint cannot accept this conversation request.";
        emit requestStateChanged();
        return false;
    }
    static const QSet<QString> scenarios={"success","failure","cancellation","timeout","idle_timeout","malformed","disconnect"};
    static const QRegularExpression id("^[A-Za-z0-9-]{1,64}$"),sha("^[0-9a-f]{64}$");
    if(clean.isEmpty()||clean.size()>MaxPrompt||contexts.size()>12||memories.size()>10||!scenarios.contains(scenario)){m_status="Assistant input exceeds its bounded contract.";emit requestStateChanged();return false;}
    QJsonArray contextValues,memoryValues;m_contextIds.clear();
    for(const QVariant& raw:contexts){const QVariantMap item=raw.toMap();const QString excerptId=item.value("id").toString(),hash=item.value("sha256").toString();if(item.size()!=6||!item.contains("file_id")||!item.contains("passage_ordinal")||!item.contains("title")||!item.contains("text")||!id.match(excerptId).hasMatch()||item.value("file_id").toInt()<0||item.value("passage_ordinal").toInt()<0||item.value("title").toString().size()>512||item.value("text").toString().size()>4096||!sha.match(hash).hasMatch()){m_status="Assistant context is invalid.";emit requestStateChanged();return false;}if(m_contextIds.contains(excerptId)) return false; m_contextIds.insert(excerptId);contextValues.append(QJsonObject::fromVariantMap(item));}
    for(const QVariant& raw:memories){const QVariantMap item=raw.toMap();if(item.size()!=3||!item.contains("category")||!item.contains("text")||!id.match(item.value("id").toString()).hasMatch()||item.value("category").toString().size()>64||item.value("text").toString().size()>1024){m_status="Assistant memory context is invalid.";emit requestStateChanged();return false;}memoryValues.append(QJsonObject::fromVariantMap(item));}
    m_turnIntent = intent;
    m_turnMetadata = {};
    m_activeId=nextId("chat");m_lastSequence=0;m_answer.clear();m_citations.clear();m_responseProvider.clear();m_responseModel.clear();emit answerChanged();m_state="running";m_status="Generating an assistant answer.";emit requestStateChanged();
    QJsonObject request{{"protocol_version",1},{"request_id",m_activeId},{"type","chat"},{"prompt",clean},
                        {"contexts",contextValues},{"memories",memoryValues},{"simulation_scenario",scenario}};
    if (!options.isEmpty()) request.insert("options", QJsonObject::fromVariantMap(options));
    send(request);
    if (m_state != "running") return false;
    m_timeout.start(deadlineMs("ELLA_ASSISTANT_FIRST_MS", simulationMode() ? 1800 : (m_mode == "hybrid" ? 300000 : 120000)));
    m_overallTimeout.start(deadlineMs("ELLA_ASSISTANT_OVERALL_MS", 300000));
    return true;
}
void AssistantService::cancel(){if(m_state!="running"||m_activeId.isEmpty())return;m_state="cancelling";m_status="Cancelling assistant answer.";emit requestStateChanged();send({{"protocol_version",1},{"request_id",nextId("cancel")},{"type","cancel"},{"target_request_id",m_activeId}});m_overallTimeout.stop();m_timeout.start(deadlineMs("ELLA_ASSISTANT_CANCEL_MS", 5000));}
void AssistantService::readOutput(){
    m_buffer+=m_process.readAllStandardOutput();if(m_buffer.size()>MaxFrame&&!m_buffer.contains('\n')){fail("Assistant sent an oversized message.");m_process.kill();return;}
    while(true){const int end=m_buffer.indexOf('\n');if(end<0)break;const QByteArray frame=m_buffer.left(end);m_buffer.remove(0,end+1);if(frame.size()+1>MaxFrame){fail("Assistant sent an oversized message.");continue;}QJsonParseError error;const QJsonDocument document=QJsonDocument::fromJson(frame,&error);if(error.error!=QJsonParseError::NoError||!document.isObject()){fail("Assistant sent a malformed message.");m_process.kill();return;}handle(document.object());}
}
void AssistantService::handle(const QJsonObject& value){
    if(value.value("protocol_version").toInt()!=1||!value.value("request_id").isString()||!value.value("type").isString()){fail("Assistant protocol mismatch.");return;}const QString type=value.value("type").toString(),requestId=value.value("request_id").toString();
    if (type == "hello") {
        if (m_connection != "starting" || requestId != m_handshakeId) return;
        m_timeout.stop();
        m_turnOptionsSupported = value.value("capabilities").toArray().contains(QJsonValue(QStringLiteral("assistant-turn-options")));
        m_connection = "available";
        if (m_state != "failed")
            m_status = simulationMode() ? "Deterministic assistant simulation is ready." : "Assistant is ready.";
        emit connectionStateChanged();
        emit requestStateChanged();
        return;
    }
    if(type=="cancel_ack"||type=="shutdown_ack")return;
    if(requestId!=m_activeId||!active())return;
    if (type == "progress" && m_mode == "hybrid") {
        if (m_state != "running") return;
        static const QHash<QString, QString> stages{
            {"preparing", "Waiting for local Qwen..."},
            {"planning", "Astra is planning the answer..."},
            {"drafting", "Qwen is drafting from your local sources..."},
            {"reviewing", "Astra is reviewing the draft..."},
            {"revising", "Qwen is revising the draft..."},
            {"fallback", "Hybrid could not finish. Qwen is answering locally..."}
        };
        const auto stage = stages.constFind(value.value("stage").toString());
        if (stage == stages.cend()) {
            fail("Unknown Assistant stage.");
            return;
        }
        m_status = stage.value();
        emit requestStateChanged();
        return;
    }
    if (m_state == "cancelling" && (type == "chunk" || type == "accepted")) return;
    if (m_state == "cancelling" && type == "success") {
        m_timeout.stop();
        m_activeId.clear();
        m_contextIds.clear();
        m_state = "cancelled";
        m_status = "Assistant answer cancelled.";
        emit requestStateChanged();
        return;
    }
    if(type=="accepted"){m_status="Assistant request accepted.";emit requestStateChanged();}
    else if(type=="chunk"){const int sequence=value.value("sequence").toInt();const QString text=value.value("text").toString();if(text.isEmpty()||sequence!=m_lastSequence+1||m_answer.size()+text.size()>MaxAnswer){fail("Assistant stream ordering or size validation failed.");return;}m_timeout.start(deadlineMs("ELLA_ASSISTANT_IDLE_MS", simulationMode() ? 1800 : 45000));m_lastSequence=sequence;m_answer+=text;emit answerChanged();}
    else if(type=="success"){m_timeout.stop();m_overallTimeout.stop();const QString answer=value.value("answer").toString(),provider=value.value("provider").toString(),model=value.value("model").toString();if(answer!=m_answer||answer.size()>MaxAnswer||provider.isEmpty()||provider.size()>64||model.isEmpty()||model.size()>256){fail("Assistant terminal answer did not match its validated stream.");return;}QVariantList citations;QSet<QString>seen;for(const QJsonValue& raw:value.value("citations").toArray()){const QString excerptId=raw.toObject().value("excerpt_id").toString();if(!m_contextIds.contains(excerptId)||seen.contains(excerptId)){fail("Assistant returned an invalid citation set.");return;}seen.insert(excerptId);citations.append(QVariantMap{{"excerptId",excerptId}});}if (!value.value("citations").isArray() || (!m_turnIntent.isEmpty() &&
            ((m_turnIntent == "library") != !citations.isEmpty() || !value.value("external_attempt").isBool()))) {
            fail("Assistant did not meet the turn evidence contract."); return;
        }
        m_turnMetadata = {{"reason", value.value("route_reason").toString().left(64)},
                          {"externalAttempt", value.value("external_attempt").toBool()}};
        m_citations=citations;m_responseProvider=provider;m_responseModel=model;m_state="succeeded";m_status="Assistant answer completed.";emit answerChanged();emit requestStateChanged();m_activeId.clear();m_contextIds.clear();}
    else if(type=="failure"){m_timeout.stop();m_overallTimeout.stop();m_state="failed";m_status=value.value("message").toString("Assistant request failed.");emit requestStateChanged();m_activeId.clear();m_contextIds.clear();}
    else if(type=="cancelled"){m_timeout.stop();m_overallTimeout.stop();m_state="cancelled";m_status="Assistant answer cancelled.";emit requestStateChanged();m_activeId.clear();m_contextIds.clear();}
    else fail("Assistant sent an unexpected message.");
}
void AssistantService::fail(const QString& message){m_timeout.stop();m_overallTimeout.stop();m_status=message;if(active()){m_state="failed";m_activeId.clear();m_contextIds.clear();emit requestStateChanged();}else if(m_connection!="available"){m_connection="unavailable";emit connectionStateChanged();emit requestStateChanged();}}
void AssistantService::timedOut()
{
    const bool request = active();
    QString message = "Assistant handshake timed out.";
    if (request) {
        if (sender() == &m_overallTimeout)
            message = "Assistant overall request deadline exceeded.";
        else if (m_state == "cancelling")
            message = "Assistant cancellation timed out.";
        else if (m_lastSequence == 0)
            message = "Assistant timed out waiting for the first response.";
        else
            message = "Assistant stopped responding during the answer.";
    }
    m_restartAfterTimeout = request;
    m_connection = "unavailable";
    fail(message);
    if (request) emit connectionStateChanged();
    m_process.kill();
}

void AssistantService::processFinished(int, QProcess::ExitStatus)
{
    stopWorker();
    m_timeout.stop();
    m_overallTimeout.stop();
    m_connection = "unavailable";
    emit connectionStateChanged();
    if (active()) fail("Assistant disconnected before a terminal result.");
    if (m_restartAfterTimeout) {
        m_restartAfterTimeout = false;
        m_buffer.clear();
        m_connection = "starting";
        emit connectionStateChanged();
        QTimer::singleShot(0, this, &AssistantService::ensureStarted);
    }
}
