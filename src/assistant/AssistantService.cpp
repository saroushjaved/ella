#include "AssistantService.h"

#include <QCoreApplication>
#include <QCryptographicHash>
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

QString prefix(const QString& input, int limit)
{
    QString text = input.left(limit);
    if (!text.isEmpty() && text.back().isHighSurrogate()) text.chop(1);
    return text;
}

// Mirror the provider's conservative token budget, counting UTF-8 bytes after
// JSON escaping. Keep each selected passage, even in multi-document requests.
bool fitLocalContext(const QString& prompt, QJsonArray& excerpts, QJsonArray& memories,
                     QJsonObject& options, QVariantMap& metadata)
{
    const auto length = options.value("style").toObject().value("length").toString();
    const int output = length == "short" ? 1024 : length == "balanced" ? 3072 : 4096;
    const int budget = 16384 - output - 512 - 640; // template reserve and system instructions
    auto history = options.value("history").toArray();
    if (history.size() % 2 || history.size() > 12) return false;
    if (!history.isEmpty() || !excerpts.isEmpty() || !memories.isEmpty()) options["route"] = "local";
    auto fits = [&] {
        const QJsonObject input{{"question", prompt}, {"excerpts", excerpts},
                                {"approved_memories", memories}, {"conversation", history}};
        return QJsonDocument(input).toJson(QJsonDocument::Compact).size() <= budget;
    };
    int removed = 0;
    while (!fits() && !history.isEmpty()) {
        history.removeFirst();
        history.removeFirst();
        ++removed;
    }
    options["history"] = history;
    metadata["historyPairsTrimmed"] = removed;
    const auto fullExcerpts = excerpts;
    const auto fullMemories = memories;
    auto limitText = [&](int limit) {
        int excerptCount = 0, memoryCount = 0;
        for (int i = 0; i < fullExcerpts.size(); ++i) {
            auto item = fullExcerpts.at(i).toObject();
            const auto full = item.value("text").toString();
            const auto text = prefix(full, limit);
            if (text != full) {
                item["text"] = text;
                item["sha256"] = QString::fromLatin1(QCryptographicHash::hash(text.toUtf8(), QCryptographicHash::Sha256).toHex());
                ++excerptCount;
            }
            excerpts[i] = item;
        }
        for (int i = 0; i < fullMemories.size(); ++i) {
            auto item = fullMemories.at(i).toObject();
            const auto full = item.value("text").toString();
            const auto text = prefix(full, qMax(96, limit / 2));
            if (text != full) {
                item["text"] = text + "…";
                ++memoryCount;
            }
            memories[i] = item;
        }
        metadata["excerptCountTrimmed"] = excerptCount;
        metadata["memoryCountTrimmed"] = memoryCount;
    };
    if (fits()) return true;
    int low = 128, high = 4096;
    while (low < high) {
        const int mid = (low + high + 1) / 2;
        limitText(mid);
        if (fits()) low = mid;
        else high = mid - 1;
    }
    limitText(low);
    return fits();
}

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
        disconnectEngine("Local Qwen stopped. Check model setup and try again.", "worker_disconnected");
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
    m_restartPending = false;
    m_connection = "stopping";
    stopWorker();
    if(m_process.state()==QProcess::NotRunning)return;
    send({{"protocol_version",1},{"request_id",nextId("shutdown")},{"type","shutdown"}});m_process.closeWriteChannel();
    if(!m_process.waitForFinished(1500)){m_process.terminate();if(!m_process.waitForFinished(500))m_process.kill();m_process.waitForFinished(500);}
}
QString AssistantService::nextId(const QString& prefix){return prefix+"-"+QString::number(++m_counter);}
void AssistantService::ensureStarted(){
    if(m_process.state()!=QProcess::NotRunning || m_connection!="starting")return;
    m_turnOptionsSupported = false;
    const QString root=QDir(QCoreApplication::applicationDirPath()).absoluteFilePath("..");
    const QString python=qEnvironmentVariable("ELLA_ASSISTANT_PYTHON",qEnvironmentVariable("ELLA_FAKE_ENGINE_PYTHON",QDir(root).filePath("engine/.venv/Scripts/python.exe")));
    QStringList arguments={"-I","-m",m_mode=="simulation"?"localforge.integration.fake_assistant":"localforge.integration.assistant_engine"};
    QProcessEnvironment environment=QProcessEnvironment::systemEnvironment();
    environment.remove("ELLA_ASSISTANT_API_KEY");
    environment.remove("ELLA_WORKER_TOKEN");
    environment.remove("OPENAI_API_KEY");
    environment.remove("CODEX_API_KEY");
    environment.remove("LLAMA_API_KEY");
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
    if (m_connection == "starting") m_timeout.start(deadlineMs("ELLA_ASSISTANT_HANDSHAKE_MS", 15000));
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

bool AssistantService::saveConfiguration(const QString& mode, const QString& model,
                                         const QString& baseUrl, const QString& encryptedKey)
{
    if (active()) return false;
    QSettings settings;
    settings.setValue("assistant/astraQuestionDraftConsent", mode == "hybrid");
    settings.setValue("assistant/mode", mode);
    settings.setValue("assistant/model", model);
    if (mode == "local") settings.setValue("assistant/baseUrl", baseUrl);
    if (mode == "cloud") settings.setValue("assistant/cloudKey", encryptedKey);
    else if (encryptedKey.isEmpty()) settings.remove("assistant/cloudKey");
    settings.sync();
    if (settings.status() != QSettings::NoError) {
        m_status = "Could not save assistant configuration.";
        emit requestStateChanged();
        return false;
    }
    // A failed settings write must not relabel an existing external connection
    // as local. Publish the new mode only once the old bridge is unavailable.
    m_connection = "unavailable";
    m_mode = mode;
    m_model = model;
    m_baseUrl = baseUrl;
    m_cloudKeyEncrypted = encryptedKey;
    m_workerDevice.clear();
    reconnect();
    emit configurationChanged();
    return true;
}

bool AssistantService::configureManaged(bool hybrid)
{
    return saveConfiguration(hybrid ? "hybrid" : "managed", "Qwen3.5-9B-Q4_K_M", m_baseUrl, m_cloudKeyEncrypted)
        && m_connection != "unavailable";
}

bool AssistantService::configureLocal(const QString& baseUrl, const QString& model)
{
    if (active()) return false;
    const QUrl url(baseUrl.trimmed(), QUrl::StrictMode);
    const QString host = url.host().toLower();
    static const QRegularExpression controls("[\\x00-\\x1f\\x7f]");
    if (!url.isValid() || (url.scheme() != "http" && url.scheme() != "https") ||
        (host != "127.0.0.1" && host != "localhost" && host != "::1") || url.port() == 0 ||
        url.authority().contains('@') || url.hasQuery() || url.hasFragment() ||
        model.trimmed().isEmpty() || model.size() > 256 || controls.match(model).hasMatch()) {
        m_status = "Choose a loopback HTTP(S) endpoint and model.";
        emit requestStateChanged();
        return false;
    }
    return saveConfiguration("local", model.trimmed(), url.toString(QUrl::FullyEncoded), m_cloudKeyEncrypted);
}

bool AssistantService::configureCloud(const QString& model, const QString& apiKey)
{
    if (active()) return false;
    static const QRegularExpression controls("[\\x00-\\x1f\\x7f]");
    if (model.trimmed().isEmpty() || model.size() > 256 || controls.match(model).hasMatch() ||
        apiKey.trimmed().isEmpty() || apiKey.size() > 4096 || controls.match(apiKey).hasMatch()) {
        m_status = "Enter a valid cloud model and API key.";
        emit requestStateChanged();
        return false;
    }
    QString error;
    const QString encrypted = SecureStorage::protect(apiKey, &error);
    if (!error.isEmpty() || encrypted.isEmpty()) {
        m_status = "Could not protect the cloud credential.";
        emit requestStateChanged();
        return false;
    }
    return saveConfiguration("cloud", model.trimmed(), m_baseUrl, encrypted);
}

bool AssistantService::removeCloudCredential()
{
    if (active()) return false;
    if (m_mode == "cloud")
        return saveConfiguration("simulation", "Qwen3.5-9B-Q4_K_M", m_baseUrl, {});
    QSettings settings;
    settings.remove("assistant/cloudKey");
    settings.sync();
    if (settings.status() != QSettings::NoError) {
        m_status = "Could not remove the cloud credential.";
        emit requestStateChanged();
        return false;
    }
    m_cloudKeyEncrypted.clear();
    emit configurationChanged();
    return true;
}

void AssistantService::useSimulation()
{
    saveConfiguration("simulation", m_model, m_baseUrl, m_cloudKeyEncrypted);
}
void AssistantService::reconnect(){
    if (active() || m_connection == "stopping") return;
    stopWorker();
    m_restartPending = false;
    if (m_process.state()!=QProcess::NotRunning) {
        m_process.kill();
        if (!m_process.waitForFinished(1500) && m_process.state()!=QProcess::NotRunning) {
            m_connection = "unavailable";
            fail("The previous assistant process is still stopping.", "shutdown_timeout");
            return;
        }
    }
    m_timeout.stop();
    m_overallTimeout.stop();
    m_buffer.clear();
    m_connection = "starting";
    m_state = "idle";
    m_errorCode.clear();
    m_status = "Restarting assistant.";
    emit connectionStateChanged();
    emit requestStateChanged();
    ensureStarted();
}
bool AssistantService::send(const QJsonObject& value){
    QByteArray data=QJsonDocument(value).toJson(QJsonDocument::Compact);
    if (data.size()+1>MaxFrame) {
        fail("Assistant request exceeds the protocol limit. Shorten the question or context.", "request_too_large");
        return false;
    }
    data.append('\n');
    if (m_process.write(data) != data.size()) {
        disconnectEngine("The assistant connection closed while sending the request.", "write_failed");
        return false;
    }
    return true;
}
bool AssistantService::sendPrompt(const QString& prompt,const QVariantList& contexts,const QVariantList& memories,const QString& scenario){
    return sendTurn(prompt, contexts, memories, {}, scenario);
}

bool AssistantService::sendTurn(const QString& prompt, const QVariantList& contexts, const QVariantList& memories,
                                const QVariantMap& options, const QString& scenario)
{
    if (!available() || active()) return false;
    m_lastSequence = 0;
    m_answer.clear();
    m_citations.clear();
    m_contextIds.clear();
    m_suppliedContexts.clear();
    m_responseProvider.clear();
    m_responseModel.clear();
    m_errorCode.clear();
    m_turnMetadata.clear();
    m_turnIntent = options.value("intent").toString();
    const auto reject = [this](const QString& reason) {
        finish("failed", reason, "invalid_request");
        emit answerChanged();
        return false;
    };
    const QString clean = prompt.trimmed();
    if (!options.isEmpty() && (!m_turnOptionsSupported
        || (m_turnIntent != "chat" && m_turnIntent != "library")
        || (m_turnIntent == "library") != !contexts.isEmpty()))
        return reject("The assistant endpoint cannot accept this conversation request.");
    static const QSet<QString> scenarios={"success","failure","cancellation","timeout","idle_timeout","malformed","disconnect","oversized","cancel_timeout"};
    static const QRegularExpression id("^[A-Za-z0-9-]{1,64}\\z"), sha("^[0-9a-f]{64}\\z");
    if (clean.isEmpty() || clean.size()>MaxPrompt || contexts.size()>12 || memories.size()>10 || !scenarios.contains(scenario))
        return reject("Assistant input exceeds its bounded contract.");
    QJsonArray contextValues, memoryValues;
    for (const auto& raw : contexts) {
        const auto item = raw.toMap();
        const auto excerptId = item.value("id").toString();
        if (item.size()!=6 || !item.contains("file_id") || !item.contains("passage_ordinal") ||
            !item.contains("title") || !item.contains("text") || !id.match(excerptId).hasMatch() ||
            item.value("file_id").toLongLong() < 0 || item.value("passage_ordinal").toLongLong() < 0 ||
            item.value("title").toString().size() > 512 || item.value("text").toString().size() > 4096 ||
            !sha.match(item.value("sha256").toString()).hasMatch() || m_contextIds.contains(excerptId))
            return reject("Assistant context is invalid.");
        m_contextIds.insert(excerptId);
        contextValues.append(QJsonObject::fromVariantMap(item));
    }
    QSet<QString> memoryIds;
    for (const auto& raw : memories) {
        const auto item = raw.toMap();
        const auto memoryId = item.value("id").toString();
        if (item.size()!=3 || !item.contains("category") || !item.contains("text") ||
            !id.match(memoryId).hasMatch() || item.value("category").toString().size()>64 ||
            item.value("text").toString().size()>1024 || memoryIds.contains(memoryId))
            return reject("Assistant memory context is invalid.");
        memoryIds.insert(memoryId);
        memoryValues.append(QJsonObject::fromVariantMap(item));
    }
    m_activeId = nextId("chat");
    m_state = "running";
    m_status = "Generating an assistant answer.";
    if (m_mode == "cloud" && (!contexts.isEmpty() || !memories.isEmpty() ||
        options.value("route") == "local" || !options.value("history").toList().isEmpty() ||
        clean.size() > 2048 || (!options.isEmpty() &&
            options.value("style").toMap() != QVariantMap{{"tone", "warm"}, {"length", "balanced"}, {"language", "auto"}}))) {
        finish("failed", "This turn needs local processing. Choose Qwen in Settings.", "private_cloud_turn");
        return false;
    }
    auto wireOptions = QJsonObject::fromVariantMap(options);
    if (!wireOptions.isEmpty() && !fitLocalContext(clean, contextValues, memoryValues, wireOptions, m_turnMetadata)) {
        finish("failed", "Shorten the question or select fewer documents to fit the local context.", "context_budget_exceeded");
        return false;
    }
    m_suppliedContexts = contextValues.toVariantList();
    QJsonObject request{{"protocol_version",1},{"request_id",m_activeId},{"type","chat"},{"prompt",clean},
                        {"contexts",contextValues},{"memories",memoryValues},{"simulation_scenario",scenario}};
    if (!wireOptions.isEmpty()) request.insert("options", wireOptions);
    if (!send(request)) return false;
    m_timeout.start(deadlineMs("ELLA_ASSISTANT_FIRST_MS", simulationMode() ? 1800 : (m_mode == "hybrid" ? 300000 : 120000)));
    m_overallTimeout.start(deadlineMs("ELLA_ASSISTANT_OVERALL_MS", 300000));
    emit answerChanged();
    emit requestStateChanged();
    return true;
}
void AssistantService::cancel()
{
    if(m_state!="running"||m_activeId.isEmpty()) return;
    m_state="cancelling";
    m_status="Cancelling assistant answer.";
    if (!send({{"protocol_version",1},{"request_id",nextId("cancel")},{"type","cancel"},{"target_request_id",m_activeId}}))
        return;
    m_overallTimeout.stop();
    m_timeout.start(deadlineMs("ELLA_ASSISTANT_CANCEL_MS", 5000));
    emit requestStateChanged();
}
void AssistantService::readOutput(){
    m_buffer+=m_process.readAllStandardOutput();
    while(m_connection == "starting" || available()) {
        const auto end = m_buffer.indexOf('\n');
        if ((end < 0 ? m_buffer.size() : end) >= MaxFrame) {
            disconnectEngine("Assistant sent an oversized message.", "frame_too_large");
            return;
        }
        if (end < 0) return;
        const QByteArray frame = m_buffer.left(end);
        m_buffer.remove(0, end+1);
        QJsonParseError error;
        const QJsonDocument document=QJsonDocument::fromJson(frame,&error);
        if(error.error!=QJsonParseError::NoError || !document.isObject()) {
            disconnectEngine("Assistant sent a malformed message.");
            return;
        }
        handle(document.object());
    }
    m_buffer.clear();
}
void AssistantService::handle(const QJsonObject& value){
    if(value.value("protocol_version").toInt()!=1||!value.value("request_id").isString()||!value.value("type").isString()){disconnectEngine("Assistant protocol mismatch.");return;}const QString type=value.value("type").toString(),requestId=value.value("request_id").toString();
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
    if (type == "progress" && m_mode == "cloud" && value.value("stage").toString() == "cloud") {
        if (m_state == "running") {
            m_status = "External processing · Sending this standalone question to OpenAI.";
            m_turnMetadata.insert("externalAttempt", true);
            emit requestStateChanged();
        }
        return;
    }
    if (type == "progress" && m_mode == "hybrid") {
        if (m_state != "running") return;
        static const QHash<QString, QString> stages{
            {"preparing", "Waiting for local Qwen..."},
            {"planning", "External processing · Astra is planning the answer..."},
            {"drafting", "Qwen is drafting from your local sources..."},
            {"reviewing", "External processing · Astra is reviewing the draft..."},
            {"revising", "Qwen is revising the draft..."},
            {"fallback", "Hybrid could not finish. Qwen is answering locally..."}
        };
        const auto stage = stages.constFind(value.value("stage").toString());
        if (stage == stages.cend()) {
            disconnectEngine("Unknown Assistant stage.");
            return;
        }
        m_status = stage.value();
        if (stage.key() == "planning" || stage.key() == "reviewing")
            m_turnMetadata.insert("externalAttempt", true);
        emit requestStateChanged();
        return;
    }
    if (m_state == "cancelling" && (type == "chunk" || type == "accepted")) return;
    if (m_state == "cancelling" && (type == "success" || type == "failure")) {
        finish("cancelled", "Assistant answer cancelled.", "cancelled");
        return;
    }
    if (type == "accepted") {
        m_status="Assistant request accepted.";
        emit requestStateChanged();
    } else if (type == "chunk") {
        const int sequence = value.value("sequence").toInt();
        const QString text = value.value("text").toString();
        if (text.isEmpty() || sequence != m_lastSequence+1 || m_answer.size()+text.size() > MaxAnswer) {
            disconnectEngine("Assistant stream ordering or size validation failed.");
            return;
        }
        m_timeout.start(deadlineMs("ELLA_ASSISTANT_IDLE_MS", simulationMode() ? 1800 : 45000));
        m_lastSequence=sequence;
        m_answer+=text;
        emit answerChanged();
    } else if (type == "success") {
        const QString answer=value.value("answer").toString();
        const QString provider=value.value("provider").toString();
        const QString model=value.value("model").toString();
        if (answer.isEmpty() || answer != m_answer || answer.size() > MaxAnswer ||
            provider.isEmpty() || provider.size() > 64 || model.isEmpty() || model.size() > 256) {
            fail("Assistant terminal answer did not match its validated stream.");
            return;
        }
        QVariantList citations;
        QSet<QString> seen;
        for (const QJsonValue& raw : value.value("citations").toArray()) {
            const QString excerptId=raw.toObject().value("excerpt_id").toString();
            if (!m_contextIds.contains(excerptId) || seen.contains(excerptId)) {
                fail("Assistant returned an invalid citation set.");
                return;
            }
            seen.insert(excerptId);
            citations.append(QVariantMap{{"excerptId",excerptId}});
        }
        if (!value.value("citations").isArray() || (!m_turnIntent.isEmpty() &&
            ((m_turnIntent == "library") != !citations.isEmpty() || !value.value("external_attempt").isBool()))) {
            fail("Assistant did not meet the turn evidence contract.");
            return;
        }
        m_turnMetadata = {{"reason", value.value("route_reason").toString().left(64)},
                          {"excerptCountTrimmed", m_turnMetadata.value("excerptCountTrimmed").toInt()},
                          {"memoryCountTrimmed", m_turnMetadata.value("memoryCountTrimmed").toInt()},
                          {"externalAttempt", value.value("external_attempt").toBool()},
                          {"complexity", value.value("complexity").toString().left(16)},
                          {"inputBytes", value.value("input_bytes").toInt()},
                          {"maxOutputTokens", value.value("max_output_tokens").toInt()},
                          {"historyPairsTrimmed", m_turnMetadata.value("historyPairsTrimmed").toInt() +
                                                  value.value("history_pairs_trimmed").toInt()}};
        m_citations=citations;
        m_responseProvider=provider;
        m_responseModel=model;
        finish("succeeded", "Assistant answer completed.");
        emit answerChanged();
    } else if (type == "failure") {
        static const QRegularExpression safeCode("^[a-z_]{1,64}$");
        const auto code = value.value("code").toString();
        if (value.value("external_attempt").toBool())
            m_turnMetadata.insert("externalAttempt", true);
        fail(value.value("message").toString("Assistant request failed.").left(512),
             safeCode.match(code).hasMatch() ? code : "provider_failed");
    } else if (type == "cancelled") {
        finish("cancelled", "Assistant answer cancelled.", "cancelled");
    } else {
        disconnectEngine("Assistant sent an unexpected message.");
    }
}

void AssistantService::finish(const QString& state, const QString& message, const QString& code)
{
    // A completion listener can submit another turn synchronously.
    m_timeout.stop();
    m_overallTimeout.stop();
    m_activeId.clear();
    m_contextIds.clear();
    m_state = state;
    m_status = message;
    m_errorCode = code;
    emit requestStateChanged();
}

void AssistantService::fail(const QString& message, const QString& code)
{
    if (active()) {
        finish("failed", message, code);
    } else if (m_connection != "stopping") {
        m_timeout.stop();
        m_overallTimeout.stop();
        m_status = message;
        m_errorCode = code;
        m_connection = "unavailable";
        emit requestStateChanged();
    }
}

void AssistantService::disconnectEngine(const QString& message, const QString& code)
{
    if (m_connection == "stopping" || m_connection == "unavailable") return;
    m_restartPending = active();
    m_connection = "unavailable";
    // Give the bridge time to drain an owned HTTP request or planner before
    // forcing termination. Never restart a failed handshake or replay the turn.
    if (m_process.state() == QProcess::Running) {
        m_process.write(QJsonDocument(QJsonObject{{"protocol_version",1},
            {"request_id",nextId("shutdown")},{"type","shutdown"}}).toJson(QJsonDocument::Compact) + '\n');
        m_process.closeWriteChannel();
        const auto handshakeId = m_handshakeId;
        QTimer::singleShot(1200, this, [this, handshakeId] {
            if (m_connection == "unavailable" && handshakeId == m_handshakeId)
                m_process.kill();
        });
    }
    fail(message, code);
    emit connectionStateChanged();
}

void AssistantService::timedOut()
{
    if (!active()) {
        disconnectEngine("Assistant handshake timed out.", "handshake_timeout");
    } else if (sender() == &m_overallTimeout) {
        disconnectEngine("Assistant overall request deadline exceeded.", "overall_timeout");
    } else if (m_state == "cancelling") {
        disconnectEngine("Assistant cancellation timed out.", "cancel_timeout");
    } else if (m_lastSequence == 0) {
        disconnectEngine("Assistant timed out waiting for the first response.", "first_response_timeout");
    } else {
        disconnectEngine("Assistant stopped responding during the answer.", "idle_timeout");
    }
}

void AssistantService::processFinished(int, QProcess::ExitStatus)
{
    stopWorker();
    m_timeout.stop();
    m_overallTimeout.stop();
    m_buffer.clear();
    if (m_connection == "stopping") return;
    const bool restart = m_restartPending || active();
    m_restartPending = false;
    const bool unexpected = m_connection != "unavailable";
    m_connection = "unavailable";
    if (unexpected)
        fail("Assistant disconnected before a terminal result.", "disconnected");
    emit connectionStateChanged();
    if (restart && m_connection == "unavailable") {
        m_connection = "starting";
        emit connectionStateChanged();
        QTimer::singleShot(0, this, &AssistantService::ensureStarted);
    }
}
