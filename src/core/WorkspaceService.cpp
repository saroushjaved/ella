#include "WorkspaceService.h"
#include "AppConfig.h"
#include "database/DatabaseManager.h"
#include "notes/NoteManager.h"
#include <QtConcurrent>
#include <QDateTime>
#include <QCryptographicHash>
#include <QRegularExpression>
#include <QScopeGuard>
#include <array>
#include <QDesktopServices>
#include <QDirIterator>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QSqlError>
#include <QSqlQuery>
#include <QSqlRecord>
#include <QTemporaryDir>
#include <QUrl>
#include <QUuid>
#include <QtCore/private/qzipreader_p.h>
#include <QtCore/private/qzipwriter_p.h>

namespace {
QVariantMap failure(const QString& error) { return {{"ok",false},{"error",error}}; }
QString localPath(const QString& value) { const QUrl url(value); return url.isLocalFile() ? url.toLocalFile() : value; }
bool writeAtomic(const QString& path, const QByteArray& data) {
    QSaveFile file(path); return file.open(QIODevice::WriteOnly) && file.write(data) == data.size() && file.commit();
}
qint64 directorySize(const QString& path) {
    qint64 bytes=0; QDirIterator it(path,QDir::Files|QDir::NoSymLinks,QDirIterator::Subdirectories);
    while(it.hasNext()) { it.next(); bytes+=it.fileInfo().size(); } return bytes;
}
struct Connection {
    QString name = "workspace_" + QUuid::createUuid().toString(QUuid::Id128);
    QSqlDatabase db;
    explicit Connection(const QString& path, bool readOnly = false) {
        db=QSqlDatabase::addDatabase("QSQLITE",name); db.setDatabaseName(path);
        db.setConnectOptions(readOnly ? "QSQLITE_BUSY_TIMEOUT=10000;QSQLITE_OPEN_READONLY" : "QSQLITE_BUSY_TIMEOUT=10000");
        db.open();
    }
    ~Connection() { db.close(); db=QSqlDatabase(); QSqlDatabase::removeDatabase(name); }
};
QString pendingPath() { return AppConfig::appDataDirectory() + "/pending-restore.json"; }
QString freshToken() { return QUuid::createUuid().toString(QUuid::Id128); }
QString stagedNote(const QString& stage, int id) {
    return stage + QStringLiteral("/notes/%1.ellanote").arg(id);
}
QString restoredNote(const QString& token, int id) {
    return QDir(AppConfig::notesDirectory()).filePath(QStringLiteral("restored-%1-%2.ellanote").arg(token).arg(id));
}
bool regularChild(const QString& parent, const QString& path, bool directory = false) {
    const QFileInfo info(path);
    const QString root = QDir(parent).canonicalPath();
    return !root.isEmpty() && !info.isSymLink() && !info.isJunction()
        && (directory ? info.isDir() : info.isFile()) && info.dir().canonicalPath() == root;
}
QString digest(const QString& path) {
    QFile file(path);
    QCryptographicHash hash(QCryptographicHash::Sha256);
    if (!file.open(QIODevice::ReadOnly) || !hash.addData(&file) || file.error() != QFileDevice::NoError) return {};
    return QString::fromLatin1(hash.result().toHex());
}
QJsonObject readPending() {
    QFile file(pendingPath());
    if (!regularChild(AppConfig::appDataDirectory(), file.fileName()) ||
        !file.open(QIODevice::ReadOnly) || file.size() > 16 * 1024 * 1024) return {};
    return QJsonDocument::fromJson(file.readAll()).object();
}

// A complete file is either published by commit or discarded, including on
// low disk space, cancellation and short reads. Never fall back to direct I/O.
bool copyAtomic(const QString& from, const QString& to, const std::atomic_bool& cancelled,
                const QString& expectedDigest = {}, const std::function<bool()>& beforeCommit = {}) {
    QFile input(from);
    QSaveFile output(to);
    if (!input.open(QIODevice::ReadOnly) || !output.open(QIODevice::WriteOnly)) return false;
    QCryptographicHash hash(QCryptographicHash::Sha256);
    const auto size = input.size();
    while (!input.atEnd() && !cancelled) {
        const auto block = input.read(1024 * 1024);
        if (block.isEmpty() || output.write(block) != block.size()) return false;
        if (!expectedDigest.isEmpty()) hash.addData(block);
    }
    return !cancelled && input.error() == QFileDevice::NoError && output.pos() == size
        && (expectedDigest.isEmpty() || QString::fromLatin1(hash.result().toHex()) == expectedDigest)
        && (!beforeCommit || beforeCommit()) && output.commit();
}

const QString sizeError = QStringLiteral("Archives allow up to 512 MiB per entry and 1 GiB in total before compression.");
const QString cancelledError = QStringLiteral("Operation cancelled.");
struct ArchiveBudget {
    qint64 bytes = 0;
    int count = 0;
    bool accept(qint64 size) {
        // QZipWriter uses classic ZIP entry counts.
        if (count >= 65534 || !WorkspaceService::archiveSizeAllowed(bytes, size)) return false;
        bytes += size;
        ++count;
        return true;
    }
};

using Directory = QHash<QString, QZipReader::FileInfo>;
QString inspectArchive(QZipReader& zip, Directory& entries) {
    if (!zip.isReadable()) return "Cannot read the archive.";
    ArchiveBudget budget;
    for (const auto& info : zip.fileInfoList()) {
        if (!budget.accept(info.size)) return sizeError;
        if (!info.isFile || info.isSymLink || entries.contains(info.filePath))
            return "Archive has unsafe or duplicate entries.";
        entries.insert(info.filePath, info);
    }
    if (zip.status() != QZipReader::NoError || !entries.contains("manifest.json")) return "Invalid archive directory.";
    return {};
}

// Qt's private ZIP reader can return empty data for a decompression error.
// Check both length and the standard ZIP CRC, also for pre-existing v1 archives.
quint32 zipCrc(QByteArrayView bytes) {
    static constexpr auto table = [] {
        std::array<quint32, 256> result{};
        for (quint32 i = 0; i < result.size(); ++i) {
            quint32 crc = i;
            for (int bit = 0; bit < 8; ++bit)
                crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0u);
            result[i] = crc;
        }
        return result;
    }();
    quint32 crc = 0xffffffffu;
    for (const unsigned char byte : bytes) crc = (crc >> 8) ^ table[(crc ^ byte) & 255u];
    return ~crc;
}
bool readEntry(QZipReader& zip, const Directory& entries, const QString& name, QByteArray& bytes) {
    auto info = entries.constFind(name);
    if (info == entries.cend()) return false;
    bytes = zip.fileData(name);
    return zip.status() == QZipReader::NoError && bytes.size() == info->size && zipCrc(bytes) == info->crc;
}

// Called on the finished backup before publishing it and again on restore.
// The staged copy is opened by the normal migration and integrity checks.
QString prepareArchive(const QString& path, const QString& stage, QJsonObject& request,
                       const std::atomic_bool& cancelled) {
    QZipReader zip(path);
    Directory entries;
    if (auto error = inspectArchive(zip, entries); !error.isEmpty()) return error;
    QByteArray bytes;
    if (!readEntry(zip, entries, "manifest.json", bytes)) return "Unreadable backup manifest.";
    const auto manifest = QJsonDocument::fromJson(bytes).object();
    if (manifest["format"] != "ella-library" || manifest["version"].toInt() != 1 ||
        !manifest["notes"].isArray() || !entries.contains("library.sqlite"))
        return "Choose a personal ELLA backup. Shareable exports cannot restore a library.";
    if (!QDir().mkpath(stage + "/notes")) return "Cannot create the staging directory.";
    const QString dbPath = stage + "/library.sqlite";
    if (cancelled) return cancelledError;
    if (!readEntry(zip, entries, "library.sqlite", bytes) || !bytes.startsWith("SQLite format 3"))
        return "Invalid backup database.";
    if (!writeAtomic(dbPath, bytes)) return "Not enough space to stage the library.";
    bytes.clear();
    {
        Connection source(dbPath, true);
        QSqlQuery q(source.db);
        if (!source.db.isOpen() || !q.exec("PRAGMA user_version") || !q.next() ||
            q.value(0).toInt() < 1 || q.value(0).toInt() > DatabaseManager::schemaVersion)
            return "This backup has an unsupported library version.";
        if (!q.exec("SELECT id,path,extension FROM files LIMIT 0") ||
            !q.exec("SELECT 1 FROM sqlite_master WHERE type='trigger' LIMIT 1") || q.next())
            return "Backup has an incompatible library schema.";
    }
    QString error;
    if (!DatabaseManager::prepareRestore(dbPath, &error)) return error;

    const QString token = freshToken();
    QJsonArray notes;
    {
        Connection db(dbPath);
        QSqlQuery check(db.db);
        if (!db.db.isOpen() ||
            !check.exec("SELECT COUNT(*) FROM files WHERE lower(extension)='ellanote'") || !check.next() ||
            check.value(0).toInt() != manifest["notes"].toArray().size())
            return "Backup notes do not match the catalog.";
        check.finish();
        if (!db.db.transaction()) return "Cannot prepare restored notes.";
        QSet<int> ids;
        for (const auto& value : manifest["notes"].toArray()) {
            if (cancelled) return cancelledError;
            const auto note = value.toObject();
            const int id = note["id"].toInt(-1);
            const QString entry = QStringLiteral("notes/%1.md").arg(id);
            if (id <= 0 || ids.contains(id) || note["entry"].toString() != entry ||
                !readEntry(zip, entries, entry, bytes))
                return "Invalid note manifest or damaged note.";
            ids.insert(id);
            const QString staged = stagedNote(stage, id);
            const QString final = restoredNote(token, id);
            if (!writeAtomic(staged, bytes)) return "Cannot stage the restored notes.";
            notes.append(QJsonObject{{"id",id}, {"sha256",QString::fromLatin1(
                QCryptographicHash::hash(bytes, QCryptographicHash::Sha256).toHex())}});
            QSqlQuery update(db.db);
            update.prepare("UPDATE files SET path=? WHERE id=? AND lower(extension)='ellanote'");
            update.addBindValue(final);
            update.addBindValue(id);
            if (!update.exec() || update.numRowsAffected() != 1) return "Backup notes do not match the catalog.";
            update.prepare("UPDATE file_index_state SET file_path=? WHERE file_id=?");
            update.addBindValue(final);
            update.addBindValue(id);
            if (!update.exec()) return "Could not relocate the note index.";
        }
        if (!db.db.commit()) return "Cannot commit the staged library.";
    }
    const auto dbHash = digest(dbPath);
    if (dbHash.isEmpty()) return "Cannot verify the staged database.";
    request = QJsonObject{{"stage",stage},{"notes",notes},{"token",token},{"sha256",dbHash}};
    return {};
}

QVariantMap stageRestore(const QString& path, const std::atomic_bool& cancelled) {
    if (QFile::exists(pendingPath())) return failure("A restore is already pending. Cancel it first.");
    QTemporaryDir temp(AppConfig::appDataDirectory() + "/restore-XXXXXX");
    if (!temp.isValid()) return failure("Cannot create restore staging directory.");
    QJsonObject request;
    const auto error = prepareArchive(path, temp.path(), request, cancelled);
    if (!error.isEmpty()) return failure(error);
    if (cancelled) return failure(cancelledError);
    const auto descriptor = QJsonDocument(request).toJson(QJsonDocument::Compact);
    if (!writeAtomic(temp.filePath(".owner"),QCryptographicHash::hash(descriptor,QCryptographicHash::Sha256)) ||
        !writeAtomic(pendingPath(),descriptor))
        return failure("Cannot schedule restore.");
    temp.setAutoRemove(false);
    return {{"ok",true},{"restartRequired",true},{"path",path}};
}

struct ExportSelection {
    bool personal = false;
    bool notes = true;
    bool annotations = true;
    bool documentNotes = true;
};

bool addRows(QJsonObject& destination, const QString& key, QSqlDatabase db, const QString& sql) {
    QSqlQuery q(db);
    q.setForwardOnly(true);
    if (!q.exec(sql)) return false;
    QJsonArray result;
    const auto fields = q.record();
    while (q.next()) {
        QJsonObject row;
        for (int i = 0; i < fields.count(); ++i)
            row[fields.fieldName(i)] = QJsonValue::fromVariant(q.value(i));
        result.append(row);
    }
    if (q.lastError().isValid()) return false;
    destination.insert(key, result);
    return true;
}

bool stripNoteMetadata(QByteArray& body) {
    body.replace("\r\n", "\n");
    if (!body.startsWith("---\n")) return true;
    const auto end = body.indexOf("\n---\n", 4);
    if (end < 0) return false;
    body.remove(0, end + 5);
    return true;
}

QString writeArchive(QSqlDatabase db, const QString& path, const ExportSelection& selection,
                     const std::atomic_bool& cancelled) {
    ArchiveBudget budget;
    QZipWriter zip(path);
    zip.setCompressionPolicy(QZipWriter::AutoCompress);
    const auto add = [&](const QString& name, const QByteArray& data) {
        if (!budget.accept(data.size())) return false;
        zip.addFile(name, data);
        return zip.status() == QZipWriter::NoError;
    };
    const auto addJson = [&](const QString& name, const QJsonObject& object) {
        return add(name, QJsonDocument(object).toJson(QJsonDocument::Compact));
    };
    QJsonObject manifest{{"format",selection.personal ? "ella-library" : "ella-export"},
                         {"version",1},{"includesOriginalFiles",false},
                         {"createdAt",QDateTime::currentDateTimeUtc().toString(Qt::ISODate)}};
    QJsonArray categories;
    if (selection.notes) {
        categories.append("notes");
        QJsonArray records;
        QSqlQuery notes(db);
        if (!notes.exec(selection.personal
                        ? "SELECT id,path,name FROM files WHERE lower(extension)='ellanote'"
                        : "SELECT id,path,name FROM files WHERE lower(extension)='ellanote' AND removed_at IS NULL"))
            return "Cannot enumerate notes.";
        while (notes.next()) {
            if (cancelled) return cancelledError;
            const int id = notes.value(0).toInt();
            QFile note(notes.value(1).toString());
            if (!note.open(QIODevice::ReadOnly)) return QStringLiteral("Cannot read note %1.").arg(id);
            if (!WorkspaceService::archiveSizeAllowed(budget.bytes, note.size())) return sizeError;
            auto body = note.readAll();
            if (body.size() != note.size() || note.error() != QFileDevice::NoError)
                return QStringLiteral("Cannot read note %1 completely.").arg(id);
            if (!selection.personal && !stripNoteMetadata(body))
                return QStringLiteral("Cannot safely strip the metadata of note %1.").arg(id);
            const auto entry = QStringLiteral("notes/%1.md").arg(id);
            if (!add(entry, body)) return sizeError;
            records.append(QJsonObject{{"id",id},{"entry",entry},{"title",notes.value(2).toString()}});
        }
        if (notes.lastError().isValid()) return "Cannot finish reading notes.";
        manifest["notes"] = records;
    }
    if (cancelled) return cancelledError;
    // Exports use a fixed column allowlist. Future assistant, account or
    // provenance columns cannot become shareable via a SELECT * expansion.
    QJsonObject exports;
    if (selection.annotations) {
        categories.append("annotations");
        if (!addRows(exports, "annotations", db, selection.personal
                ? "SELECT a.*,f.path AS source_path FROM annotations a JOIN files f ON f.id=a.file_id"
                : "SELECT a.file_id,a.target_type,a.annotation_type,a.page_number,a.char_start,a.char_end,"
                  "a.anchor_text,a.content,a.time_start_ms,a.time_end_ms FROM annotations a "
                  "JOIN files f ON f.id=a.file_id WHERE f.removed_at IS NULL"))
            return "Cannot read annotations.";
    }
    if (selection.documentNotes) {
        categories.append("documentNotes");
        if (!addRows(exports, "documentNotes", db, selection.personal
                ? "SELECT n.*,f.path AS source_path FROM document_notes n JOIN files f ON f.id=n.file_id"
                : "SELECT n.file_id,n.title,n.body FROM document_notes n JOIN files f ON f.id=n.file_id WHERE f.removed_at IS NULL"))
            return "Cannot read document notes.";
    }
    if (selection.personal && !addRows(exports, "sourceLinks", db, "SELECT * FROM note_links"))
        return "Cannot read source links.";
    if (!exports.isEmpty() && !addJson("annotations.json", exports)) return sizeError;
    if (cancelled) return cancelledError;
    if (selection.personal) {
        categories.append("library");
        categories.append("assistant");
        QFile file(db.databaseName());
        if (!file.open(QIODevice::ReadOnly)) return "Cannot open the snapshot.";
        if (!budget.accept(file.size())) return sizeError;
        zip.addFile("library.sqlite", &file);
        if (file.error() != QFileDevice::NoError) return "Cannot read the snapshot.";
        QJsonObject assistant;
        if (!addRows(assistant,"conversations",db,"SELECT * FROM assistant_conversations") ||
            !addRows(assistant,"messages",db,"SELECT * FROM assistant_messages") ||
            !addRows(assistant,"citations",db,"SELECT * FROM assistant_citations") ||
            !addRows(assistant,"memorySuggestions",db,"SELECT * FROM memory_suggestions") ||
            !addRows(assistant,"memories",db,"SELECT * FROM assistant_memories") ||
            !addRows(assistant,"executionDrafts",db,"SELECT * FROM execution_drafts") ||
            !addRows(assistant,"activity",db,"SELECT * FROM assistant_activity"))
            return "Cannot read the assistant history.";
        if (!addJson("assistant.json", assistant)) return sizeError;
    }
    manifest["categories"] = categories;
    if (!addJson("manifest.json", manifest)) return sizeError;
    zip.close();
    return zip.status() == QZipWriter::NoError ? QString() : QStringLiteral("Cannot finish the archive.");
}

bool archiveDestination(const QString& path, const QString& parent, bool personal) {
    const auto target = QFileInfo(path);
    if (target.isSymLink() || target.isJunction() || target.isDir() || parent.isEmpty() ||
        target.dir().canonicalPath() != parent || target.fileName().contains(':')) return false;
    const auto extension = target.suffix().toLower();
    if (extension == "ellanote" || extension == (personal ? "ella-export" : "ella-backup")) return false;
    const QString profile = QDir(AppConfig::appDataDirectory()).canonicalPath();
    if (profile.isEmpty()) return false;
    // Portable profiles may hold their own archives at the root. Never
    // replace the live DB, sidecars, locks, credential files or staged data.
    if (parent.compare(profile,Qt::CaseInsensitive) == 0)
        return extension == "zip" || extension == (personal ? "ella-backup" : "ella-export");
    return !parent.startsWith(profile + '/',Qt::CaseInsensitive);
}

QVariantMap backup(const QString& path, const ExportSelection& selection, const std::atomic_bool& cancelled) {
    if (path.isEmpty()) return failure("Choose a destination file.");
    if (!selection.personal && !selection.notes && !selection.documentNotes && !selection.annotations)
        return failure("Choose at least one category to export.");
    const auto target = QFileInfo(path);
    const auto parent = target.dir().canonicalPath();
    if (!archiveDestination(path,parent,selection.personal))
        return failure("Choose a separate archive file.");
    const bool overwriting = target.exists();
    const auto previousTime = target.lastModified();
    const auto previousBytes = target.size();
    QTemporaryDir temp(QDir(AppConfig::appDataDirectory()).filePath("backup-work-XXXXXX"));
    if (!temp.isValid()) return failure("Cannot create a backup working directory.");
    const auto archivePath = temp.filePath("archive.zip");
    {
        Connection source(AppConfig::databasePath());
        if (!source.db.isOpen()) return failure("Cannot open the library.");
        if (selection.personal) {
            const auto snapshot = temp.filePath("library.sqlite");
            QSqlQuery q(source.db);
            q.prepare("VACUUM INTO ?");
            q.addBindValue(snapshot);
            if (!q.exec()) return failure("Cannot create the library snapshot. Check available space.");
            if (!WorkspaceService::archiveSizeAllowed(0, QFileInfo(snapshot).size())) return failure(sizeError);
            Connection copy(snapshot);
            if (!copy.db.isOpen()) return failure("Cannot open the snapshot.");
            const auto error = writeArchive(copy.db, archivePath, selection, cancelled);
            if (!error.isEmpty()) return failure(error);
        } else {
            // A read transaction supplies a consistent view without copying
            // the whole private database into a temporary export file.
            if (!source.db.transaction()) return failure("Cannot begin the knowledge export.");
            const auto error = writeArchive(source.db, archivePath, selection, cancelled);
            source.db.rollback();
            if (!error.isEmpty()) return failure(error);
        }
    }
    if (cancelled) return failure(cancelledError);
    if (selection.personal) {
        QJsonObject preflight;
        const auto error = prepareArchive(archivePath, temp.filePath("preflight"), preflight, cancelled);
        if (!error.isEmpty()) return failure(error);
    } else {
        QZipReader zip(archivePath);
        Directory entries;
        if (auto error = inspectArchive(zip, entries); !error.isEmpty()) return failure(error);
        for (auto entry = entries.cbegin(); entry != entries.cend(); ++entry) {
            if (cancelled) return failure(cancelledError);
            QByteArray bytes;
            if (!readEntry(zip, entries, entry.key(), bytes)) return failure("Export data failed verification.");
        }
    }
    const auto stillCurrent = [&] {
        const QFileInfo current(path);
        return archiveDestination(path,parent,selection.personal) && overwriting == current.exists()
            && (!overwriting || (previousTime == current.lastModified() && previousBytes == current.size()));
    };
    if (!stillCurrent() || !copyAtomic(archivePath, path, cancelled, {}, stillCurrent))
        return failure(cancelled ? cancelledError : "Cannot save the archive. The destination is unchanged.");
    return {{"ok",true},{"path",path},{"includesOriginalFiles",false}};
}

bool validStage(const QJsonObject& request) {
    const auto stage = request["stage"].toString();
    static const QRegularExpression name(QStringLiteral("^restore-[A-Za-z0-9]{6}$"));
    QFile owner(stage + "/.owner");
    return QDir::isAbsolutePath(stage) && name.match(QFileInfo(stage).fileName()).hasMatch()
        && regularChild(AppConfig::appDataDirectory(), stage, true)
        && regularChild(stage, stage + "/notes", true)
        && regularChild(stage,owner.fileName()) && owner.open(QIODevice::ReadOnly) && owner.size() == 32
        && owner.readAll() == QCryptographicHash::hash(QJsonDocument(request).toJson(QJsonDocument::Compact),
                                                       QCryptographicHash::Sha256);
}

// Only remove files generated in the validated staging directory. Never
// recursively remove a path supplied by a restore request.
void clearStage(const QJsonObject& request) {
    const QString stage = request["stage"].toString();
    if (!validStage(request)) return;
    for (const auto& note : request["notes"].toArray()) {
        const int id = note.toObject()["id"].toInt(-1);
        const auto path = stagedNote(stage, id);
        if (id > 0 && regularChild(stage + "/notes", path)) QFile::remove(path);
    }
    const QString database = stage + "/library.sqlite";
    if (regularChild(stage, database)) QFile::remove(database);
    QFile::remove(stage + "/.owner");
    QDir(stage).rmdir("notes");
    QDir().rmdir(stage);
}

bool checkpoint(const QString& path) {
    if (!regularChild(AppConfig::appDataDirectory(), path)) return false;
    {
        Connection current(path);
        QSqlQuery q(current.db);
        if (!current.db.isOpen() || !q.exec("PRAGMA journal_mode=DELETE") ||
            !q.next() || q.value(0).toString() != "delete") return false;
    }
    return !QFile::exists(path + "-wal") && !QFile::exists(path + "-shm") && !QFile::exists(path + "-journal");
}

QString installRestore(const QJsonObject& request) {
    const QString stage = request["stage"].toString();
    const QString token = request["token"].toString();
    const QString stagedDb = stage + "/library.sqlite";
    const QString dbHash = request["sha256"].toString();
    static const QRegularExpression validToken(QStringLiteral("^[a-f0-9]{32}$"));
    if (!validStage(request) || !validToken.match(token).hasMatch() || !request["notes"].isArray() ||
        !regularChild(stage, stagedDb) || dbHash.size() != 64 || digest(stagedDb) != dbHash)
        return "The pending restore is missing or damaged. Select the backup again.";
    const auto notesDir = AppConfig::notesDirectory();
    const auto notes = request["notes"].toArray();
    if (!notes.isEmpty() && (QDir(notesDir).canonicalPath().isEmpty() ||
        QFileInfo(notesDir).isSymLink() || QFileInfo(notesDir).isJunction())) return "Cannot safely locate the notes folder.";

    // Re-read the staged catalog. An omitted, duplicated or substituted
    // note must fail before changing the installed library.
    QHash<int, QString> expected;
    {
        Connection catalog(stagedDb, true);
        QSqlQuery q(catalog.db);
        if (!catalog.db.isOpen() || !q.exec("SELECT id,path FROM files WHERE lower(extension)='ellanote'"))
            return "Cannot read the staged note catalog.";
        while (q.next()) expected.insert(q.value(0).toInt(), q.value(1).toString());
        if (q.lastError().isValid() || expected.size() != notes.size()) return "Incomplete staged note catalog.";
    }
    for (const auto& record : notes) {
        const auto note = record.toObject();
        const int id = note["id"].toInt(-1);
        const QString from = stagedNote(stage, id);
        const QString to = restoredNote(token, id);
        const QString hash = note["sha256"].toString();
        if (id <= 0 || expected.take(id) != to || !regularChild(stage + "/notes", from) ||
            hash.size() != 64 || digest(from) != hash || QFileInfo(to).isSymLink() ||
            (QFileInfo::exists(to) && (!regularChild(notesDir, to) || digest(to) != hash)))
            return "A staged note is missing, changed or unsafe. Select the backup again.";
    }

    QStringList installed;
    auto rollback = qScopeGuard([&] {
        for (const auto& path : installed) QFile::remove(path);
    });
    for (const auto& record : notes) {
        const auto note = record.toObject();
        const int id = note["id"].toInt();
        const auto to = restoredNote(token, id);
        // A prior interruption may have left this exact, verified copy.
        const auto hash = note["sha256"].toString();
        if (QFileInfo::exists(to)) {
            if (!regularChild(notesDir,to) || digest(to) != hash) return "A note changed during restore.";
            continue;
        }
        if (!copyAtomic(stagedNote(stage, id), to, false, hash, [&] {
                return !QFileInfo::exists(to) && !QFileInfo(to).isSymLink();
            }))
            return "Cannot save restored notes. Check your notes folder and free space.";
        installed.append(to);
    }
    const QString current = AppConfig::databasePath();
    if (QFileInfo::exists(current)) {
        // Ensure WAL state is durable in the original single file first.
        // A failed checkpoint or failed preservation leaves that file live.
        if (!checkpoint(current) || !QFile::copy(current, current + ".before-restore-" + freshToken()))
            return "Cannot preserve the current database. Close other programs and check free space.";
    } else if (QFileInfo(current).isSymLink() || QFile::exists(current + "-wal") ||
               QFile::exists(current + "-shm") || QFile::exists(current + "-journal")) {
        return "Found an incomplete library. Preserve its files before retrying.";
    }

    // Consume the request before the single atomic commit. If interrupted
    // earlier, replay verifies already copied notes. At or after this point
    // startup sees one complete database and cannot replay a stale request.
    if (!copyAtomic(stagedDb, current, false, dbHash, [&] {
            return validStage(request) && readPending() == request && QFile::remove(pendingPath());
        })) return "Cannot install the restored library. Check free space and permissions.";
    rollback.dismiss();
    return {};
}
}

WorkspaceService::WorkspaceService(QObject* parent):QObject(parent) {
    connect(&m_worker,&QFutureWatcher<QVariantMap>::finished,this,[this] {
        const auto result=m_worker.result(); m_busy=false; m_status=result.value("ok").toBool()?"Complete":result.value("error").toString();
        emit busyChanged(); emit statusChanged(); emit operationFinished(result);
    });
}
WorkspaceService::~WorkspaceService() { cancelOperation(); m_worker.waitForFinished(); }
QVariantMap WorkspaceService::launch(const QString& label,std::function<QVariantMap()> operation) {
    if(m_busy) return failure("Another library operation is running.");
    m_cancelled=false; m_busy=true; m_status=label; emit busyChanged(); emit statusChanged();
    m_worker.setFuture(QtConcurrent::run(std::move(operation))); return {{"ok",true},{"queued",true}};
}
QVariantMap WorkspaceService::backupLibrary(const QString& path) {
    return launch("Checking and saving private backup…", [this,path] {
        return backup(localPath(path), {true}, m_cancelled);
    });
}
QVariantMap WorkspaceService::exportKnowledge(const QString& path, bool notes, bool annotations, bool documentNotes) {
    const ExportSelection selection{false, notes, annotations, documentNotes};
    return launch("Exporting selected knowledge…", [this,path,selection] {
        return backup(localPath(path), selection, m_cancelled);
    });
}
QVariantMap WorkspaceService::restoreLibrary(const QString& path) {
    return launch("Checking and staging restore…", [this,path] {
        return stageRestore(localPath(path), m_cancelled);
    });
}
bool WorkspaceService::restorePending() const { return QFile::exists(pendingPath()); }
bool WorkspaceService::cancelPendingRestore() {
    if (m_busy || !restorePending()) return false;
    const auto request = readPending();
    if (!QFile::remove(pendingPath())) return false;
    clearStage(request);
    emit busyChanged();
    return true;
}
QVariantMap WorkspaceService::storageStatus() const {
    return {{"databaseBytes",QFileInfo(AppConfig::databasePath()).size()}, {"cacheBytes",directorySize(AppConfig::cacheDirectory())},
            {"componentBytes",directorySize(AppConfig::appDataDirectory()+"/components")},{"notesBytes",directorySize(AppConfig::notesDirectory())}};
}
QVariantMap WorkspaceService::clearDerivedCaches() {
    return launch("Clearing preview caches…",[this]{
        // Only managed preview files are removable; content indexes and personal notes are untouched.
        QDirIterator it(AppConfig::cacheDirectory(),QDir::Files|QDir::NoSymLinks,QDirIterator::Subdirectories);
        int failed=0;
        while (it.hasNext()) {
            if (m_cancelled) return failure(cancelledError);
            if (!QFile::remove(it.next())) ++failed;
        }
        return failed ? failure("Some cache files are in use. Close their previews and retry.") : QVariantMap{{"ok",true}};
    });
}
bool WorkspaceService::clearHistory() { QSqlQuery q(DatabaseManager::instance().database()); return q.exec("DELETE FROM retrieval_events"); }
QVariantMap WorkspaceService::createSourceNote(int fileId,const QString& title,const QString& quote,const QVariantMap& anchor) {
    QSqlQuery source(DatabaseManager::instance().database()); source.prepare("SELECT name,path FROM files WHERE id=?"); source.addBindValue(fileId);
    if(!source.exec() || !source.next()) return failure("Source is no longer in the library.");
    NoteManager notes;
    const QString html=QStringLiteral("<h1>%1</h1><blockquote>%2</blockquote><p>Source: @file_%3 — %4</p><p>%5</p>")
        .arg(title.toHtmlEscaped(),quote.toHtmlEscaped()).arg(fileId).arg(source.value(0).toString().toHtmlEscaped(),anchor.value("locator").toString().toHtmlEscaped());
    const auto note=notes.createNote(title,"","","","",html);
    if(note.isEmpty()) return failure("Could not save note.");
    QSqlQuery link(DatabaseManager::instance().database()); link.prepare("INSERT INTO note_links(note_file_id,source_file_id,anchor_json) VALUES(?,?,?)");
    link.addBindValue(note.value("id")); link.addBindValue(fileId); link.addBindValue(QString::fromUtf8(QJsonDocument::fromVariant(anchor).toJson(QJsonDocument::Compact)));
    if(!link.exec()) return failure("Note saved, but the source link could not be saved.");
    emit notesChanged(); return {{"ok",true},{"id",note.value("id")}};
}
QVariantList WorkspaceService::backlinks(int fileId) const {
    QSqlQuery q(DatabaseManager::instance().database()); q.prepare("SELECT f.id,f.name,l.anchor_json FROM note_links l JOIN files f ON f.id=l.note_file_id WHERE l.source_file_id=?"); q.addBindValue(fileId);
    QVariantList result; if(q.exec()) while(q.next()) result.append(QVariantMap{{"id",q.value(0)},{"name",q.value(1)},{"anchor",QJsonDocument::fromJson(q.value(2).toByteArray()).toVariant()}}); return result;
}
bool WorkspaceService::openReleasePage() const { return QDesktopServices::openUrl(QUrl("https://github.com/saroushjaved/ella/releases")); }
bool WorkspaceService::applyPendingRestore(QString* error) {
    if (error) error->clear();
    if (!QFile::exists(pendingPath())) return true;
    const auto request = readPending();
    const auto problem = installRestore(request);
    if (!problem.isEmpty()) {
        const bool cleared = !QFile::exists(pendingPath()) || QFile::remove(pendingPath());
        if (error) *error = problem + (cleared
            ? " Existing library preserved. Restore cancelled."
            : " Existing library preserved. Could not remove the pending restore.");
        if (!cleared) return false;
    }
    clearStage(request);
    return problem.isEmpty();
}
