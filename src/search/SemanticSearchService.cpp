#include "SemanticSearchService.h"
#include "core/AppConfig.h"
#include "database/DatabaseManager.h"

#include <QDir>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QSqlQuery>

namespace {
// Only scores and passage identities come from the interchangeable helper.
// Never let a stale search process supply document text or navigation data.
QVariantList verifiedPassages(const QJsonArray& hits)
{
    QVariantList results;
    QSet<qint64> seen;
    QSqlQuery q(DatabaseManager::instance().database());
    q.prepare("SELECT p.text,p.anchor_type,p.page_number,p.char_start,p.char_end,p.time_start_ms,p.locator "
              "FROM passages p JOIN files f ON f.id=p.file_id WHERE p.id=? AND p.file_id=? AND p.ordinal=? "
              "AND f.removed_at IS NULL AND f.status=0");
    for (const auto& value : hits) {
        const auto hit = value.toObject();
        const auto id = hit.value("passageId").toInteger(-1);
        const int fileId = hit.value("fileId").toInt(-1);
        const int ordinal = hit.value("passageOrdinal").toInt(-1);
        if (id < 1 || fileId < 1 || ordinal < 0 || seen.contains(id) || !hit.value("score").isDouble()) continue;
        q.bindValue(0, id);
        q.bindValue(1, fileId);
        q.bindValue(2, ordinal);
        if (!q.exec() || !q.next() || hit.value("text").toString() != q.value(0).toString()) continue;
        seen.insert(id);
        QVariantMap anchor{{"anchorType", q.value(1)}, {"pageNumber", q.value(2)}, {"charStart", q.value(3)},
                           {"charEnd", q.value(4)}, {"timeStartMs", q.value(5)}, {"locator", q.value(6)},
                           {"passageOrdinal", ordinal}, {"quote", q.value(0).toString().left(500)}};
        results.append(QVariantMap{{"fileId", fileId}, {"passageId", id}, {"passageOrdinal", ordinal},
                       {"text", q.value(0)}, {"anchorType", q.value(1)}, {"pageNumber", q.value(2)},
                       {"locator", q.value(6)}, {"score", hit.value("score").toDouble()}, {"anchor", anchor}});
    }
    return results;
}
}

SemanticSearchService::SemanticSearchService(QObject* parent) : QObject(parent)
{
    m_deadline.setSingleShot(true);
    connect(&m_deadline, &QTimer::timeout, this, [this] {
        failAll(QStringLiteral("Semantic helper timed out. Retry or use full-text search."));
    });
}

SemanticSearchService::~SemanticSearchService()
{
    if (m_process) {
        m_process->disconnect(this);
        m_process->closeWriteChannel();
        if (!m_process->waitForFinished(1500)) {
            m_process->kill();
            m_process->waitForFinished(1000);
        }
    }
}

QString SemanticSearchService::helperPath() const { return qEnvironmentVariable("ELLA_SEMANTIC_HELPER_PATH").trimmed(); }
bool SemanticSearchService::available() const { return QFileInfo(helperPath()).isFile(); }
void SemanticSearchService::refresh()
{
    if (m_process && m_process->program() != helperPath()) cancel();
    m_status = available() ? QStringLiteral("Search by meaning is ready.") : QStringLiteral("Install or choose the semantic component in Settings.");
    emit stateChanged();
}

bool SemanticSearchService::ensureProcess()
{
    if (m_process && m_process->state() != QProcess::NotRunning) return true;
    const QString executable = helperPath();
    if (!QFileInfo(executable).isFile()) return false;
    auto* process = new QProcess(this);
    m_process = process;
    process->setProgram(executable);
    process->setArguments({QStringLiteral("--database"), AppConfig::databasePath(), QStringLiteral("--index-dir"), QDir(AppConfig::cacheDirectory()).filePath(QStringLiteral("semantic"))});
    process->setStandardErrorFile(QProcess::nullDevice());
    connect(process, &QProcess::started, this, &SemanticSearchService::sendNext);
    connect(process, &QProcess::readyReadStandardOutput, this, &SemanticSearchService::consumeOutput);
    connect(process, &QProcess::errorOccurred, this, [this, process](QProcess::ProcessError) {
        if (m_process == process) failAll(QStringLiteral("Semantic helper stopped. Check the installed component."));
    });
    connect(process, &QProcess::finished, this, [this, process](int, QProcess::ExitStatus) {
        if (m_process != process) return;
        if (busy()) failAll(QStringLiteral("Semantic helper exited before completing the request."));
        else stopProcess();
    });
    m_status = QStringLiteral("Starting search-by-meaning component…");
    m_deadline.start(15000);
    process->start();
    return true;
}

quint64 SemanticSearchService::enqueue(const QString& query, const QVariantMap& values, bool rebuild)
{
    if (m_queue.size() + (m_active.id ? 1 : 0) >= 4) {
        m_status = QStringLiteral("Meaning-search queue is full. Wait for the current search to finish.");
        emit stateChanged();
        return 0;
    }
    Request request;
    request.id = m_nextId++;
    request.query = query;
    request.rebuild = rebuild;
    QVariantMap command = values;
    command[QStringLiteral("requestId")] = QVariant::fromValue<qulonglong>(request.id);
    request.payload = QJsonDocument::fromVariant(command).toJson(QJsonDocument::Compact) + '\n';
    m_queue.enqueue(request);
    if (!ensureProcess()) {
        m_queue.removeLast();
        m_status = QStringLiteral("The optional semantic component is unavailable.");
        emit stateChanged();
        return 0;
    }
    sendNext();
    emit stateChanged();
    return request.id;
}

quint64 SemanticSearchService::search(const QString& query, int limit)
{
    const QString trimmed = query.trimmed();
    if (trimmed.isEmpty() || trimmed.size() > 4096) return 0;
    return enqueue(trimmed, {{"command", "search"}, {"query", trimmed}, {"limit", qBound(1, limit, 100)}});
}

quint64 SemanticSearchService::relatedPassages(int fileId, int passageOrdinal, int limit)
{
    if (fileId < 0 || passageOrdinal < 0) return 0;
    return enqueue({}, {{"command", "related"}, {"fileId", fileId}, {"passageOrdinal", passageOrdinal}, {"limit", qBound(1, limit, 100)}});
}

bool SemanticSearchService::rebuildIndex() { return enqueue({}, {{"command", "rebuild"}}, true) != 0; }

void SemanticSearchService::sendNext()
{
    if (!m_process || m_process->state() != QProcess::Running || m_active.id || m_queue.isEmpty()) return;
    m_active = m_queue.dequeue();
    m_status = m_active.rebuild ? QStringLiteral("Building semantic passage index…") : QStringLiteral("Searching passages by meaning…");
    const int overrideMs = qEnvironmentVariableIntValue("ELLA_SEMANTIC_REQUEST_MS");
    m_deadline.start(overrideMs > 0 ? qBound(100, overrideMs, 3600000) : m_active.rebuild ? 1800000 : 60000);
    if (m_process->write(m_active.payload) != m_active.payload.size()) {
        failAll(QStringLiteral("Could not send work to the semantic helper."));
        return;
    }
    emit stateChanged();
}

void SemanticSearchService::consumeOutput()
{
    if (!m_process) return;
    m_stdout += m_process->readAllStandardOutput();
    if (m_stdout.size() > 8 * 1024 * 1024) {
        failAll(QStringLiteral("Semantic helper response exceeded the size limit."));
        return;
    }
    const auto newline = m_stdout.indexOf('\n');
    if (newline < 0) return;
    const auto response = QJsonDocument::fromJson(m_stdout.left(newline)).object();
    const auto results = response.value("results");
    const auto error = response.value("error");
    if (!m_active.id || !m_stdout.mid(newline + 1).trimmed().isEmpty()
        || response.value("requestId").toInteger(-1) != qint64(m_active.id)
        || (!error.isUndefined() && !error.isString())
        || (error.toString().isEmpty() && (!results.isArray() || results.toArray().size() > 100))) {
        failAll(QStringLiteral("Semantic helper returned an invalid or out-of-order response."));
        return;
    }
    m_stdout.clear();
    m_deadline.stop();
    const auto completed = m_active;
    m_active = {};
    const bool ok = error.toString().isEmpty();
    m_status = ok ? QStringLiteral("Search by meaning is ready.")
                  : QStringLiteral("Semantic search failed. Check the component and rebuild the index.");
    if (completed.rebuild)
        emit indexFinished(ok, ok ? QStringLiteral("Semantic passage index built.") : m_status);
    else
        emit resultsReady(completed.id, completed.query, ok ? verifiedPassages(results.toArray()) : QVariantList(),
                          ok ? QString() : m_status);
    emit stateChanged();
    sendNext();
}

void SemanticSearchService::stopProcess()
{
    m_stdout.clear();
    m_deadline.stop();
    if (!m_process) return;
    auto* old = m_process.data();
    m_process = nullptr;
    old->disconnect(this);
    if (old->state() == QProcess::NotRunning) old->deleteLater();
    else {
        connect(old, &QProcess::finished, old, &QObject::deleteLater);
        old->kill();
    }
}

void SemanticSearchService::failAll(const QString& error)
{
    // Slots may synchronously retry. Detach the failed process and queue before
    // delivering any signals so late exits cannot cancel the new operation.
    stopProcess();
    QQueue<Request> failed;
    failed.swap(m_queue);
    if (m_active.id) failed.prepend(m_active);
    m_active = {};
    m_status = error;
    for (const auto& request : failed) {
        if (request.rebuild) emit indexFinished(false, error);
        else emit resultsReady(request.id, request.query, {}, error);
    }
    emit stateChanged();
}

void SemanticSearchService::cancel() { failAll(QStringLiteral("Meaning search cancelled.")); }
