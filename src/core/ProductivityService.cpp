#include "ProductivityService.h"
#include "ProductivityDocuments.h"
#include "AppConfig.h"

#include <QCryptographicHash>
#include <QDirIterator>
#include <QJsonArray>
#include <QJsonDocument>
#include <QRegularExpression>
#include <QSaveFile>
#include <QTemporaryFile>
#include <QUrl>
#include <QtConcurrent>
#include <filesystem>

namespace {
constexpr int batchLimit = 100;
constexpr qint64 fileLimit = 64 * 1024 * 1024;
QVariantMap message(const QString& status) { return {{"status",status}}; }
QString hash(QByteArrayView data) { return QString::fromLatin1(QCryptographicHash::hash(data,QCryptographicHash::Sha256).toHex()); }
QString journal(const QString& root) {
    return AppConfig::appDataDirectory() + "/file-undo-" + hash(root.toUtf8()) + ".json";
}

bool safeName(const QString& name) {
    static const QRegularExpression reserved(
        R"([\\/:*?"<>|\x00-\x1f\x{202a}-\x{202e}\x{2066}-\x{2069}]|^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$))",
        QRegularExpression::CaseInsensitiveOption);
    return !name.isEmpty() && name.size() <= 180 && name == name.trimmed() &&
           !name.startsWith('.') && !name.endsWith('.') && !reserved.match(name).hasMatch();
}
bool protectedDirectory(const QString& path) {
    const QString profile = QDir(AppConfig::appDataDirectory()).canonicalPath();
    if (profile.isEmpty()) return true;
    // Use canonical directories (including ancestors) to catch junctions and
    // native Windows short names. Also protect a not-yet-created destination.
    if (path.compare(profile,Qt::CaseInsensitive) == 0 ||
        path.startsWith(profile + '/', Qt::CaseInsensitive)) return true;
    QDir ancestor(path);
    do {
        const QString canonical = ancestor.canonicalPath();
        if (!canonical.isEmpty() && canonical.compare(profile,Qt::CaseInsensitive) == 0) return true;
    } while (ancestor.cdUp());
    return false;
}
bool usableRoot(const QString& root) {
    const QFileInfo info(root);
    return !root.isEmpty() && !root.startsWith("//") && info.isDir() && !info.isRoot()
        && !info.isSymLink() && !info.isJunction() && info.canonicalFilePath() == root
        && !protectedDirectory(root);
}

// Allow only direct children and at most one explicitly named subfolder.
// Validate again at commit and undo, including previously nonexistent paths.
bool validPath(const QString& root, const QString& relative, bool source) {
    if (!usableRoot(root)) return false;
    const auto parts = relative.split('/');
    if (parts.size() > 2 || !safeName(parts.last())) return false;
    QString parent = root;
    if (parts.size() == 2) {
        if (!safeName(parts.first())) return false;
        parent = QDir(root).filePath(parts.first());
        const QFileInfo folder(parent);
        if (protectedDirectory(parent) || folder.isSymLink() || folder.isJunction() ||
            (folder.exists() && (!folder.isDir() || folder.canonicalFilePath() != parent))) return false;
    }
    const QFileInfo info(QDir(parent).filePath(parts.last()));
    if (info.isSymLink() || info.isJunction() || info.isShortcut()) return false;
    if (!source) return !info.exists();
    // A hard-link alias can expose a profile file despite a safe-looking path.
    std::error_code ec;
    return info.isFile() && !info.isHidden() && info.size() <= fileLimit
        && info.suffix().compare("ellanote", Qt::CaseInsensitive) != 0
        && info.dir().canonicalPath() == parent
        && std::filesystem::hard_link_count(info.filesystemFilePath(),ec) == 1 && !ec;
}
QString fingerprint(const QString& root, const QString& relative, const std::atomic_bool& stop) {
    if (!validPath(root,relative,true)) return {};
    QFile file(QDir(root).filePath(relative));
    if (!file.open(QIODevice::ReadOnly)) return {};
    QCryptographicHash digest(QCryptographicHash::Sha256);
    while (!file.atEnd()) {
        const auto bytes = file.read(256 * 1024);
        if (bytes.isEmpty() || stop || file.pos() > fileLimit) return {};
        digest.addData(bytes);
    }
    return file.error() == QFileDevice::NoError && file.pos() == file.size()
        ? QString::fromLatin1(digest.result().toHex()) : QString();
}

QVariantMap scan(const QString& root, const std::atomic_bool& stop) {
    if (!usableRoot(root)) return message("Choose an existing local work folder, outside ELLA's profile.");
    QDirIterator it(root, QDir::Files | QDir::Readable | QDir::NoSymLinks);
    QHash<qint64,int> counts;
    QVariantList files;
    int skipped = 0;
    while (it.hasNext() && files.size() < 500 && !stop) {
        it.next();
        const auto name = it.fileName();
        if (!validPath(root, name, true)) { ++skipped; continue; }
        const auto size = it.fileInfo().size();
        ++counts[size];
        files.append(QVariantMap{{"name",name},{"bytes",size},{"duplicateOf",""},
            {"editable",ProductivityDocuments::supports(it.fileInfo().suffix().toLower())}});
    }
    QHash<QString,QString> seen;
    qint64 budget = 512 * 1024 * 1024;
    bool partial = false;
    for (auto& value : files) {
        if (stop) return message("Scan cancelled.");
        auto file = value.toMap();
        const auto size = file["bytes"].toLongLong();
        if (counts[size] < 2) continue;
        if (budget < size) { partial = true; continue; }
        budget -= size;
        const auto name = file["name"].toString();
        const auto digest = fingerprint(root, name, stop);
        if (digest.isEmpty()) { partial = true; continue; }
        if (seen.contains(digest)) { file["duplicateOf"] = seen[digest]; value = file; }
        else seen.insert(digest, name);
    }
    auto result = message(QString("%1 files%2. %3%4").arg(files.size())
        .arg(it.hasNext() ? " (first 500)" : "")
        .arg(skipped ? QString("%1 excluded by size or path policy. ").arg(skipped) : QString())
        .arg(partial ? "Duplicate scan incomplete." : "Matching content is marked."));
    result["folder"] = root;
    result["files"] = files;
    return result;
}

QVariantMap change(const QString& from, const QString& to, const QString& digest) {
    return {{"from",from},{"to",to},{"digest",digest}};
}
QVariantMap propose(const QVariantList& actions, bool undo = false, const QByteArray& bytes = {}) {
    return {{"preview",actions},{"undo",undo},{"bytes",bytes},
            {"status",undo ? "Confirm this reversal. Created files move to Recovered drafts."
                           : "Review all paths. Applying replaces the previous undo record for this folder."}};
}
QVariantMap inverse(const QString& root, const std::atomic_bool& cancelled) {
    QFile saved(journal(root));
    if (!saved.open(QIODevice::ReadOnly) || saved.size() > 512*1024) return message("No usable undo record.");
    const auto prior = QJsonDocument::fromJson(saved.readAll()).array();
    if (prior.isEmpty() || prior.size() > batchLimit) return message("Invalid undo record.");
    QVariantList actions;
    for (const auto& value : prior) {
        const auto item = value.toObject();
        const auto from = item["from"].toString();
        const auto to = item["to"].toString();
        const auto digest = item["digest"].toString();
        if (digest.size() != 64) return message("Invalid undo record.");
        // Journal entries are written before each batch. Already reversed or
        // never attempted changes need no work after an interrupted operation.
        if (!from.isEmpty() && validPath(root, to, false) && fingerprint(root,from,cancelled) == digest)
            continue;
        QString original = from;
        if (from.isEmpty()) {
            original = "Recovered drafts/" + to;
            if (!validPath(root,original,false)) {
                const auto suffix = QFileInfo(to).suffix();
                original = "Recovered drafts/" + QFileInfo(to).completeBaseName().left(130) + '-' +
                           QUuid::createUuid().toString(QUuid::Id128) + '.' + suffix;
            }
        }
        if (!validPath(root,original,false) || fingerprint(root,to,cancelled) != digest)
            return message("Undo stopped. A file changed, went missing or has a name conflict.");
        actions.append(change(to,original,digest));
    }
    if (actions.isEmpty()) return message("No changes remain to reverse.");
    return propose(actions,true);
}

bool publish(const QString& root,const QString& relative,const QByteArray& bytes) {
    QTemporaryFile temp(QDir(root).filePath(".ella-save-XXXXXX"));
    if (!temp.open() || temp.write(bytes) != bytes.size() || !temp.flush()) return false;
    temp.close();
    if (!validPath(root,relative,false) || !temp.rename(QDir(root).filePath(relative))) return false;
    temp.setAutoRemove(false);
    return true;
}

QVariantMap commit(const QString& root, const QVariantList& actions, const QByteArray& bytes, bool undo,
                   const std::atomic_bool& cancelled) {
    const auto current = [&](const QVariantMap& item) {
        const auto source = item["from"].toString();
        const auto expected = item["digest"].toString();
        return expected.size() == 64 && validPath(root,item["to"].toString(),false)
            && (source.isEmpty() ? !bytes.isEmpty() && hash(bytes) == expected
                                 : fingerprint(root,source,cancelled) == expected);
    };
    for (const auto& value : actions)
        if (cancelled || !current(value.toMap()))
            return message(cancelled ? "Cancelled before applying changes." : "A file changed or a destination exists. Refresh the preview.");
    // Preserve the previous reversal if the new operation cannot even start.
    QByteArray previous;
    if (!undo) {
        QFile old(journal(root));
        if (old.exists()) {
            if (!old.open(QIODevice::ReadOnly) || old.size() > 512*1024) return message("Cannot preserve the previous undo record.");
            previous = old.readAll();
            if (previous.size() != old.size()) return message("Cannot read the previous undo record.");
            old.close();
        }
        QSaveFile saved(journal(root));
        const auto json = QJsonDocument::fromVariant(actions).toJson(QJsonDocument::Compact);
        if (!saved.open(QIODevice::WriteOnly) || saved.write(json) != json.size() || !saved.commit())
            return message("Could not save the undo record. No changes made.");
    }
    int count = 0;
    for (const auto& value : actions) {
        const auto item = value.toMap();
        const auto from = item["from"].toString();
        const auto to = item["to"].toString();
        if (cancelled || !current(item)) break;
        if (to.contains('/') && !QDir(root).mkpath(to.section('/',0,0))) break;
        if (!validPath(root, to, false) || cancelled) break;
        if (from.isEmpty()) {
            if (!publish(root, to, bytes)) break;
        } else if (!QFile::rename(QDir(root).filePath(from), QDir(root).filePath(to))) break;
        ++count;
    }
    const bool complete = count == actions.size();
    if (complete && undo) QFile::remove(journal(root));
    if (!undo && count == 0) {
        if (previous.isEmpty()) QFile::remove(journal(root));
        else {
            QSaveFile old(journal(root));
            if (!old.open(QIODevice::WriteOnly) || old.write(previous) != previous.size() || !old.commit())
                return message("No files changed. Could not recover the previous undo record.");
        }
    }
    const auto status = complete ? QString("%1 changes applied.").arg(count)
                                  : QString("Stopped after %1 of %2 changes. Review Undo to recover.").arg(count).arg(actions.size());
    auto result = scan(root,cancelled);
    result["status"] = status;
    if (complete && !undo && count == 1 && actions.first().toMap().value("from").toString().isEmpty())
        result["created"] = QDir(root).filePath(actions.first().toMap().value("to").toString());
    if (!result.contains("files")) result["files"] = QVariantList();
    return result;
}
}

ProductivityService::ProductivityService(QObject* parent) : QObject(parent) {
    connect(&m_worker,&QFutureWatcher<QVariantMap>::finished,this,[this] {
        const auto result = m_worker.result();
        m_status = result.value("status").toString();
        if (result.contains("folder")) m_folder = result.value("folder").toString();
        if (result.contains("files")) m_files = result.value("files").toList();
        m_canUndo = !m_folder.isEmpty() && QFile::exists(journal(m_folder));
        if (!m_cancelled) {
            m_preview = result.value("preview").toList();
            m_undo = result.value("undo").toBool();
            m_bytes = result.value("bytes").toByteArray();
        }
        m_busy = false;
        emit changed();
        if (result.contains("created")) emit documentCreated(result.value("created").toString());
        if (!m_cancelled && result.contains("draft"))
            emit draftReady(result.value("name").toString(),result.value("draft").toString());
    });
}
ProductivityService::~ProductivityService() {
    m_cancelled = true;
    m_worker.waitForFinished();
}
void ProductivityService::start(const QString& label, std::function<QVariantMap()> operation) {
    if (m_busy) return;
    m_busy = true;
    m_cancelled = false;
    m_preview.clear();
    m_bytes.clear();
    m_status = label;
    emit changed();
    m_worker.setFuture(QtConcurrent::run(std::move(operation)));
}
void ProductivityService::cancel() {
    m_cancelled = true;
    m_preview.clear();
    m_bytes.clear();
    m_status = m_busy ? "Stopping…" : "Preview discarded.";
    emit changed();
}
void ProductivityService::chooseFolder(const QString& path) {
    if (m_busy) return;
    m_files.clear();
    m_folder.clear();
    m_canUndo = false;
    start("Checking files…",[this,path] {
        const QUrl url(path);
        const QString selected = QDir::fromNativeSeparators(url.isLocalFile() ? url.toLocalFile() : path);
        if (!QDir::isAbsolutePath(selected) || selected.startsWith("//") || QFileInfo(selected).isSymLink()
            || QFileInfo(selected).isJunction()) return message("Choose a local folder without links.");
        return scan(QDir(selected).canonicalPath(),m_cancelled);
    });
}
void ProductivityService::loadDraft(const QString& name) {
    start("Reading text…",[root=m_folder,name] {
        if (!safeName(name) || !validPath(root,name,true)) return message("Choose an available file.");
        const QString path = QDir(root).filePath(name);
        QString error;
        const auto text = ProductivityDocuments::extract(path,&error);
        if (!error.isEmpty()) return message(error);
        const auto info = QFileInfo(path);
        auto result = message("Editing extracted text only. Save a new copy to preserve the original.");
        result["name"] = info.completeBaseName() + "-revised." + info.suffix().toLower();
        result["draft"] = text;
        return result;
    });
}
void ProductivityService::previewDocument(const QString& name,const QString& text) {
    start("Preparing document…",[root=m_folder,name,text] {
        if (!safeName(name) || !validPath(root,name,false)) return message("Use a new filename inside the selected folder.");
        QString error;
        const auto bytes = ProductivityDocuments::render(QFileInfo(name).suffix().toLower(), text, &error);
        if (bytes.isEmpty()) return message(error);
        auto create = change({},name,hash(bytes));
        create["bytes"] = bytes.size();
        return propose({create},false,bytes);
    });
}
void ProductivityService::previewMove(const QStringList& files,const QString& child) {
    previewChanges(files,child,{});
}
void ProductivityService::previewRename(const QString& from,const QString& to) {
    previewChanges({from},{},to);
}
void ProductivityService::previewChanges(const QStringList& names,const QString& child,const QString& rename) {
    start("Checking each selected file…",[this,root=m_folder,names,child,rename] {
        if (names.isEmpty() || names.size() > batchLimit || (!safeName(child) && !safeName(rename)))
            return message("Select 1 to 100 files and a valid destination name.");
        QVariantList actions;
        QSet<QString> seen;
        for (const auto& name : names) {
            if (!safeName(name) || seen.contains(name.toCaseFolded())) return message("Invalid or repeated filename.");
            seen.insert(name.toCaseFolded());
            const auto to = child.isEmpty() ? rename : child + "/" + name;
            if (QFileInfo(name).suffix() != QFileInfo(to).suffix()) return message("Keep the existing file extension.");
            const auto digest = fingerprint(root,name,m_cancelled);
            if (digest.isEmpty() || !validPath(root,to,false)) return message("File unavailable or destination exists.");
            actions.append(change(name,to,digest));
        }
        return propose(actions);
    });
}
void ProductivityService::previewUndo() {
    start("Checking recovery record…",[this,root=m_folder] { return inverse(root,m_cancelled); });
}
void ProductivityService::apply() {
    if (m_busy || m_preview.isEmpty()) return;
    start("Applying reviewed changes…",[this,root=m_folder,actions=m_preview,bytes=m_bytes,undo=m_undo] {
        return commit(root,actions,bytes,undo,m_cancelled);
    });
}
