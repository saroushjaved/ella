
#include "DatabaseManager.h"
#include "core/AppConfig.h"

#include <QDateTime>
#include <QDebug>
#include <QFile>
#include <QFileInfo>
#include <QSqlError>
#include <QSqlQuery>
#include <QUuid>

DatabaseManager& DatabaseManager::instance()
{
    static DatabaseManager instance;
    return instance;
}

bool DatabaseManager::prepareRestore(const QString& stagingPath, QString* error)
{
    DatabaseManager staged;
    staged.m_restorePath = stagingPath;
    staged.m_connectionName = QUuid::createUuid().toString(QUuid::Id128);
    if (!QFileInfo(stagingPath).isFile() || !staged.initialize()) {
        if (error) *error = QStringLiteral("The backup failed the library startup check. %1").arg(staged.lastError());
        return false;
    }
    // The only file installed at restart is the main database. Leave no
    // uncheckpointed pages behind in a staging WAL.
    bool ready;
    {
        QSqlQuery q(staged.database());
        ready = q.exec(QStringLiteral("PRAGMA journal_mode=DELETE")) && q.next()
             && q.value(0).toString() == QStringLiteral("delete");
    }
    staged.closeConnection();
    if (!ready && error) *error = QStringLiteral("Could not checkpoint the staged library.");
    return ready;
}

bool DatabaseManager::initialize()
{
    m_lastError.clear();

    if (QSqlDatabase::contains(m_connectionName)) {
        QSqlDatabase existing = QSqlDatabase::database(m_connectionName);
        if (existing.isOpen()) {
            return true;
        }
        existing.close();
        existing = QSqlDatabase();
        QSqlDatabase::removeDatabase(m_connectionName);
    }

    if (!openConnection() || !validateIntegrity() || !migrate() || !pruneCorruptedIndexRows()) {
        qCritical() << "Library could not be opened. Existing data has been preserved:" << m_lastError;
        closeConnection();
        return false;
    }
    return true;
}

QSqlDatabase DatabaseManager::database() const
{
    return QSqlDatabase::database(m_connectionName);
}

QString DatabaseManager::lastError() const
{
    return m_lastError;
}

bool DatabaseManager::openConnection()
{
    QSqlDatabase db = QSqlDatabase::addDatabase(QStringLiteral("QSQLITE"), m_connectionName);
    db.setDatabaseName(m_restorePath.isEmpty() ? AppConfig::databasePath() : m_restorePath);
    db.setConnectOptions(QStringLiteral("QSQLITE_BUSY_TIMEOUT=10000"));

    if (!db.open()) {
        m_lastError = db.lastError().text();
        return false;
    }

    QSqlQuery config(db);
    config.exec(QStringLiteral("PRAGMA foreign_keys=ON"));
    config.exec(QStringLiteral("PRAGMA journal_mode=WAL"));
    return true;
}

void DatabaseManager::closeConnection()
{
    if (!QSqlDatabase::contains(m_connectionName)) {
        return;
    }

    QSqlDatabase db = QSqlDatabase::database(m_connectionName);
    db.close();
    db = QSqlDatabase();
    QSqlDatabase::removeDatabase(m_connectionName);
}

bool DatabaseManager::validateIntegrity()
{
    QSqlQuery query(database());
    if (!query.exec(QStringLiteral("PRAGMA quick_check"))) {
        m_lastError = query.lastError().text();
        return false;
    }

    if (!query.next()) {
        m_lastError = QStringLiteral("No response from PRAGMA quick_check");
        return false;
    }

    const QString quickCheckResult = query.value(0).toString().trimmed().toLower();
    if (quickCheckResult != QStringLiteral("ok")) {
        m_lastError = QStringLiteral("quick_check failed: %1").arg(quickCheckResult);
        return false;
    }

    return true;
}

bool DatabaseManager::pruneCorruptedIndexRows()
{
    auto exec = [&](const QString& sql) -> bool {
        QSqlQuery query(database());
        if (!query.exec(sql)) {
            m_lastError = query.lastError().text();
            return false;
        }
        return true;
    };

    QSqlDatabase db = database();
    if (!db.transaction()) { m_lastError = db.lastError().text(); return false; }
    const bool ok =
        exec(QStringLiteral("DELETE FROM file_index_state WHERE file_id NOT IN (SELECT id FROM files)")) &&
        exec(QStringLiteral("DELETE FROM file_content_fts WHERE file_id NOT IN (SELECT id FROM files)")) &&
        exec(QStringLiteral("DELETE FROM passage_fts WHERE file_id NOT IN (SELECT id FROM files)")) &&
        exec(QStringLiteral("DELETE FROM annotations WHERE file_id NOT IN (SELECT id FROM files)")) &&
        exec(QStringLiteral("DELETE FROM document_notes WHERE file_id NOT IN (SELECT id FROM files)"));

    if (ok && db.commit()) return true;
    if (ok) m_lastError = db.lastError().text();
    db.rollback();
    return false;
}

bool DatabaseManager::createTables()
{
    QSqlQuery query(database());

    const QString createFilesTable = R"(
        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            extension TEXT,
            mime_type TEXT,
            size_bytes INTEGER DEFAULT 0,
            created_at TEXT,
            modified_at TEXT,
            indexed_at TEXT,
            status INTEGER DEFAULT 0,
            technical_domain TEXT,
            subject TEXT,
            subtopic TEXT,
            location TEXT,
            source TEXT,
            author TEXT,
            document_type TEXT,
            remarks TEXT,
            content_hash TEXT,
            removed_at TEXT
        )
    )";

    if (!query.exec(createFilesTable)) {
        qCritical() << "Failed to create files table:" << query.lastError().text();
        return false;
    }

    auto ensureTableColumn = [&](const QString& tableName,
                                 const QString& columnName,
                                 const QString& definition) -> bool {
        QSqlQuery alterQuery(database());
        const QString sql = QString("ALTER TABLE %1 ADD COLUMN %2 %3")
                                .arg(tableName, columnName, definition);

        if (!alterQuery.exec(sql)) {
            const QString err = alterQuery.lastError().text();
            if (!err.contains("duplicate column name", Qt::CaseInsensitive)) {
                qCritical() << "Failed to add column" << columnName
                            << "to table" << tableName << ":" << err;
                return false;
            }
        }

        return true;
    };

    if (!ensureTableColumn("files", "technical_domain", "TEXT")) return false;
    if (!ensureTableColumn("files", "subject", "TEXT")) return false;
    if (!ensureTableColumn("files", "subtopic", "TEXT")) return false;
    if (!ensureTableColumn("files", "location", "TEXT")) return false;
    if (!ensureTableColumn("files", "source", "TEXT")) return false;
    if (!ensureTableColumn("files", "author", "TEXT")) return false;
    if (!ensureTableColumn("files", "document_type", "TEXT")) return false;
    if (!ensureTableColumn("files", "remarks", "TEXT")) return false;
    if (!ensureTableColumn("files", "content_hash", "TEXT")) return false;
    if (!ensureTableColumn("files", "removed_at", "TEXT")) return false;

    const QString createCollectionsTable = R"(
        CREATE TABLE IF NOT EXISTS collections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            parent_collection_id INTEGER,
            UNIQUE(name, parent_collection_id)
        )
    )";

    if (!query.exec(createCollectionsTable)) {
        qCritical() << "Failed to create collections table:" << query.lastError().text();
        return false;
    }

    if (!ensureTableColumn("collections", "parent_collection_id", "INTEGER")) return false;

    const QString createFileCollectionsTable = R"(
        CREATE TABLE IF NOT EXISTS file_collections (
            file_id INTEGER NOT NULL,
            collection_id INTEGER NOT NULL,
            PRIMARY KEY (file_id, collection_id)
        )
    )";

    if (!query.exec(createFileCollectionsTable)) {
        qCritical() << "Failed to create file_collections table:" << query.lastError().text();
        return false;
    }

    const QString createCollectionRulesTable = R"(
        CREATE TABLE IF NOT EXISTS collection_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            collection_id INTEGER NOT NULL,
            field_name TEXT NOT NULL,
            operator_type TEXT NOT NULL,
            value TEXT NOT NULL
        )
    )";

    if (!query.exec(createCollectionRulesTable)) {
        qCritical() << "Failed to create collection_rules table:" << query.lastError().text();
        return false;
    }

    const QString createDocumentNotesTable = R"(
        CREATE TABLE IF NOT EXISTS document_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_id INTEGER NOT NULL,
            title TEXT,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    )";

    if (!query.exec(createDocumentNotesTable)) {
        qCritical() << "Failed to create document_notes table:" << query.lastError().text();
        return false;
    }

    const QString createAnnotationsTable = R"(
        CREATE TABLE IF NOT EXISTS annotations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_id INTEGER NOT NULL,
            target_type TEXT NOT NULL,
            annotation_type TEXT NOT NULL,
            page_number INTEGER,
            char_start INTEGER,
            char_end INTEGER,
            anchor_text TEXT,
            x REAL DEFAULT 0,
            y REAL DEFAULT 0,
            width REAL DEFAULT 0,
            height REAL DEFAULT 0,
            color TEXT,
            content TEXT,
            time_start_ms INTEGER,
            time_end_ms INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    )";

    if (!query.exec(createAnnotationsTable)) {
        qCritical() << "Failed to create annotations table:" << query.lastError().text();
        return false;
    }

    if (!ensureTableColumn("annotations", "time_start_ms", "INTEGER")) return false;
    if (!ensureTableColumn("annotations", "time_end_ms", "INTEGER")) return false;

    if (!query.exec("CREATE INDEX IF NOT EXISTS idx_document_notes_file_id ON document_notes(file_id)")) {
        qCritical() << "Failed to create idx_document_notes_file_id:" << query.lastError().text();
        return false;
    }

    if (!query.exec("CREATE INDEX IF NOT EXISTS idx_annotations_file_target ON annotations(file_id, target_type)")) {
        qCritical() << "Failed to create idx_annotations_file_target:" << query.lastError().text();
        return false;
    }

    if (!query.exec("CREATE INDEX IF NOT EXISTS idx_annotations_file_page ON annotations(file_id, page_number)")) {
        qCritical() << "Failed to create idx_annotations_file_page:" << query.lastError().text();
        return false;
    }

    if (!query.exec("CREATE INDEX IF NOT EXISTS idx_annotations_file_target_time ON annotations(file_id, target_type, time_start_ms)")) {
        qCritical() << "Failed to create idx_annotations_file_target_time:" << query.lastError().text();
        return false;
    }

    const QString createFileIndexStateTable = R"(
        CREATE TABLE IF NOT EXISTS file_index_state (
            file_id INTEGER PRIMARY KEY,
            file_path TEXT,
            file_size_bytes INTEGER DEFAULT 0,
            file_modified_at TEXT,
            content_hash TEXT,
            indexed_at TEXT,
            status TEXT,
            last_error TEXT,
            extractor TEXT
        )
    )";

    if (!query.exec(createFileIndexStateTable)) {
        qCritical() << "Failed to create file_index_state table:" << query.lastError().text();
        return false;
    }

    if (!query.exec(
            "CREATE INDEX IF NOT EXISTS idx_file_index_state_status ON file_index_state(status)")) {
        qCritical() << "Failed to create idx_file_index_state_status:" << query.lastError().text();
        return false;
    }

    const QString createContentFtsTable = R"(
        CREATE VIRTUAL TABLE IF NOT EXISTS file_content_fts
        USING fts5(file_id UNINDEXED, content_text)
    )";

    if (!query.exec(createContentFtsTable)) {
        qWarning() << "Failed to create file_content_fts table (content search will be metadata-only):"
                   << query.lastError().text();
    }

    const QString createCloudConnectionsTable = R"(
        CREATE TABLE IF NOT EXISTS cloud_connections (
            provider TEXT PRIMARY KEY,
            account_email TEXT,
            access_token_enc TEXT NOT NULL,
            refresh_token_enc TEXT,
            expires_at TEXT,
            connected_at TEXT,
            updated_at TEXT
        )
    )";

    if (!query.exec(createCloudConnectionsTable)) {
        qCritical() << "Failed to create cloud_connections table:" << query.lastError().text();
        return false;
    }

    const QString createCloudFileMapTable = R"(
        CREATE TABLE IF NOT EXISTS cloud_file_map (
            file_id INTEGER NOT NULL,
            provider TEXT NOT NULL,
            cloud_item_id TEXT,
            cloud_path TEXT,
            content_hash TEXT,
            last_synced_at TEXT,
            PRIMARY KEY (file_id, provider)
        )
    )";

    if (!query.exec(createCloudFileMapTable)) {
        qCritical() << "Failed to create cloud_file_map table:" << query.lastError().text();
        return false;
    }

    const QString createSyncJobsTable = R"(
        CREATE TABLE IF NOT EXISTS sync_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider TEXT NOT NULL,
            job_type TEXT NOT NULL,
            payload_json TEXT,
            status TEXT NOT NULL,
            retry_count INTEGER DEFAULT 0,
            next_retry_at TEXT,
            last_error TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    )";

    if (!query.exec(createSyncJobsTable)) {
        qCritical() << "Failed to create sync_jobs table:" << query.lastError().text();
        return false;
    }

    if (!query.exec("CREATE INDEX IF NOT EXISTS idx_sync_jobs_status_retry ON sync_jobs(status, next_retry_at)")) {
        qCritical() << "Failed to create idx_sync_jobs_status_retry:" << query.lastError().text();
        return false;
    }

    const QString createRetrievalEventsTable = R"(
        CREATE TABLE IF NOT EXISTS retrieval_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            query_text TEXT,
            file_id INTEGER,
            latency_ms INTEGER,
            useful_state TEXT,
            metadata_json TEXT,
            created_at TEXT NOT NULL
        )
    )";

    if (!query.exec(createRetrievalEventsTable)) {
        qCritical() << "Failed to create retrieval_events table:" << query.lastError().text();
        return false;
    }

    if (!query.exec(
            "CREATE INDEX IF NOT EXISTS idx_retrieval_events_type_time ON retrieval_events(event_type, created_at)")) {
        qCritical() << "Failed to create idx_retrieval_events_type_time:" << query.lastError().text();
        return false;
    }

    return true;
}

bool DatabaseManager::migrate()
{
    QSqlDatabase db = database();
    QSqlQuery version(db);
    if (!version.exec(QStringLiteral("PRAGMA user_version")) || !version.next()) {
        m_lastError = version.lastError().text();
        return false;
    }
    const int current = version.value(0).toInt();
    version.finish();
    constexpr int supported = schemaVersion;
    if (current > supported) {
        m_lastError = QStringLiteral("This library was created by a newer ELLA. Install that version to open it.");
        return false;
    }
    if (current == supported) return true;
    // VACUUM INTO creates a consistent snapshot including WAL pages. Never move,
    // replace or reset the source database when a migration fails.
    if (m_restorePath.isEmpty() && db.tables().contains(QStringLiteral("files"))) {
        const QString backup = AppConfig::databasePath() + QStringLiteral(".before-v%1-").arg(schemaVersion)
            + QDateTime::currentDateTimeUtc().toString(QStringLiteral("yyyyMMdd-HHmmsszzz")) + QStringLiteral(".sqlite");
        QSqlQuery copy(db);
        copy.prepare(QStringLiteral("VACUUM INTO ?"));
        copy.addBindValue(backup);
        if (!copy.exec()) {
            m_lastError = QStringLiteral("Migration backup failed: %1").arg(copy.lastError().text());
            return false;
        }
    }
    if (!db.transaction()) { m_lastError = db.lastError().text(); return false; }
    if (!createTables()) {
        db.rollback();
        m_lastError = QStringLiteral("Schema migration failed; the original library and pre-migration backup are preserved.");
        return false;
    }
    const QStringList changes = {
        QStringLiteral("CREATE TABLE IF NOT EXISTS watched_roots(id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, exclusions_json TEXT NOT NULL DEFAULT '[]', enabled INTEGER NOT NULL DEFAULT 1, last_scan_at TEXT, last_error TEXT)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS library_jobs(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, payload_json TEXT NOT NULL, status TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0, last_error TEXT, updated_at TEXT NOT NULL)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS index_jobs(file_id INTEGER PRIMARY KEY, force INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'queued', last_error TEXT)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS passages(id INTEGER PRIMARY KEY, file_id INTEGER NOT NULL, ordinal INTEGER NOT NULL, text TEXT NOT NULL, anchor_type TEXT NOT NULL DEFAULT 'text', page_number INTEGER, char_start INTEGER, char_end INTEGER, time_start_ms INTEGER, locator TEXT, UNIQUE(file_id,ordinal))"),
        QStringLiteral("CREATE VIRTUAL TABLE IF NOT EXISTS passage_fts USING fts5(passage_id UNINDEXED,file_id UNINDEXED,content_text)"),
        QStringLiteral("DELETE FROM passage_fts"),
        QStringLiteral("INSERT INTO passage_fts(passage_id,file_id,content_text) SELECT id,file_id,text FROM passages"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_passages_file ON passages(file_id,ordinal)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS favorites(file_id INTEGER PRIMARY KEY, created_at TEXT NOT NULL)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS file_tags(file_id INTEGER NOT NULL, tag TEXT NOT NULL COLLATE NOCASE, PRIMARY KEY(file_id,tag))"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_file_tags_tag ON file_tags(tag,file_id)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS saved_searches(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, query_text TEXT NOT NULL, filters_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS reading_positions(file_id INTEGER PRIMARY KEY, anchor_json TEXT NOT NULL, opened_at TEXT NOT NULL)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS note_links(note_file_id INTEGER NOT NULL, source_file_id INTEGER NOT NULL, anchor_json TEXT NOT NULL DEFAULT '{}', PRIMARY KEY(note_file_id,source_file_id,anchor_json))"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS embedding_versions(model_id TEXT PRIMARY KEY, model_sha256 TEXT NOT NULL, dimension INTEGER NOT NULL, chunk_tokens INTEGER NOT NULL DEFAULT 400, overlap_tokens INTEGER NOT NULL DEFAULT 60, indexed_at TEXT)"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_files_hash ON files(content_hash)"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_files_active_sort ON files(removed_at,indexed_at DESC,id)"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_files_extension ON files(extension)"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_file_collections_collection ON file_collections(collection_id,file_id)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS assistant_conversations(id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', provider_mode TEXT NOT NULL DEFAULT 'local' CHECK(provider_mode IN ('local','cloud')), status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived')), created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS assistant_messages(id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES assistant_conversations(id) ON DELETE CASCADE, sequence INTEGER NOT NULL, role TEXT NOT NULL CHECK(role IN ('user','assistant','system')), status TEXT NOT NULL CHECK(status IN ('pending','streaming','completed','interrupted','failed')), content TEXT NOT NULL DEFAULT '', provider TEXT, model TEXT, error_code TEXT, created_at TEXT NOT NULL, completed_at TEXT, UNIQUE(conversation_id,sequence))"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_assistant_messages_conversation ON assistant_messages(conversation_id,sequence)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS assistant_citations(message_id TEXT NOT NULL REFERENCES assistant_messages(id) ON DELETE CASCADE, ordinal INTEGER NOT NULL, file_id INTEGER NOT NULL, passage_ordinal INTEGER, title TEXT NOT NULL DEFAULT '', locator_json TEXT NOT NULL DEFAULT '{}', excerpt_sha256 TEXT NOT NULL, PRIMARY KEY(message_id,ordinal))"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_assistant_citations_file ON assistant_citations(file_id,message_id)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS memory_suggestions(id TEXT PRIMARY KEY, message_id TEXT NOT NULL REFERENCES assistant_messages(id) ON DELETE CASCADE, proposed_text TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'preference', rationale TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')), created_at TEXT NOT NULL, reviewed_at TEXT)"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_memory_suggestions_status ON memory_suggestions(status,created_at)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS assistant_memories(id TEXT PRIMARY KEY, suggestion_id TEXT UNIQUE REFERENCES memory_suggestions(id) ON DELETE SET NULL, memory_text TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'preference', provenance_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT)"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_assistant_memories_active ON assistant_memories(deleted_at,updated_at DESC)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS execution_drafts(id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES assistant_conversations(id) ON DELETE CASCADE, message_id TEXT NOT NULL REFERENCES assistant_messages(id) ON DELETE CASCADE, project_id TEXT, objective TEXT NOT NULL, rationale TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','handed_off','expired')), created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_execution_drafts_conversation ON execution_drafts(conversation_id,created_at DESC)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS assistant_activity(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, conversation_id TEXT REFERENCES assistant_conversations(id) ON DELETE SET NULL, entity_id TEXT, safe_metadata_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL)"),
        QStringLiteral("CREATE INDEX IF NOT EXISTS idx_assistant_activity_time ON assistant_activity(created_at DESC,id DESC)"),
        QStringLiteral("CREATE TABLE IF NOT EXISTS assistant_turn_details(message_id TEXT PRIMARY KEY REFERENCES assistant_messages(id) ON DELETE CASCADE, intent TEXT NOT NULL CHECK(intent IN ('chat','library')), configured_mode TEXT NOT NULL, route TEXT NOT NULL, reason TEXT NOT NULL, external_attempt INTEGER NOT NULL CHECK(external_attempt IN (0,1)))"),
        QStringLiteral(R"(CREATE TABLE projects(
            id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, directory TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '', objective TEXT NOT NULL DEFAULT '', deadline TEXT NOT NULL DEFAULT '',
            forge_id TEXT NOT NULL DEFAULT '', archived INTEGER NOT NULL DEFAULT 0))"),
        QStringLiteral("INSERT INTO projects(id,name) VALUES('personal','Personal')"),
        QStringLiteral("CREATE TABLE workspace_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1),project_id TEXT NOT NULL REFERENCES projects,board_imported INTEGER NOT NULL DEFAULT 0)"),
        QStringLiteral("INSERT INTO workspace_state(singleton,project_id) VALUES(1,'personal')"),
        QStringLiteral("CREATE TABLE project_files(project_id TEXT REFERENCES projects,file_id INTEGER REFERENCES files ON DELETE CASCADE, PRIMARY KEY(project_id,file_id))"),
        QStringLiteral("CREATE INDEX project_files_by_file ON project_files(file_id)"),
        QStringLiteral("CREATE TABLE project_entries(id INTEGER PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects, kind TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"),
        QStringLiteral("ALTER TABLE assistant_conversations ADD COLUMN project_id TEXT NOT NULL DEFAULT 'personal'"),
        QStringLiteral("ALTER TABLE assistant_memories ADD COLUMN project_id TEXT NOT NULL DEFAULT 'personal'"),
        QStringLiteral("ALTER TABLE assistant_memories ADD COLUMN expires TEXT NOT NULL DEFAULT ''"),
        QStringLiteral("CREATE VIEW active_chats AS SELECT * FROM assistant_conversations WHERE project_id=(SELECT project_id FROM workspace_state)"),
        QStringLiteral("CREATE VIEW available_memories AS SELECT * FROM assistant_memories WHERE deleted_at IS NULL AND project_id=(SELECT project_id FROM workspace_state) AND (expires='' OR expires>date('now','localtime'))"),
        QStringLiteral(R"(CREATE VIEW scoped_files AS SELECT f.* FROM files f, workspace_state s
            WHERE f.removed_at IS NULL AND ((s.project_id='personal' AND NOT EXISTS(SELECT 1 FROM project_files pf WHERE pf.file_id=f.id))
            OR EXISTS(SELECT 1 FROM project_files pf WHERE pf.file_id=f.id AND pf.project_id=s.project_id)))"),
        QStringLiteral("CREATE TABLE last_chat(project_id TEXT PRIMARY KEY REFERENCES projects, conversation_id TEXT REFERENCES assistant_conversations ON DELETE CASCADE)"),
        QStringLiteral("CREATE TABLE turn_context(message_id TEXT PRIMARY KEY REFERENCES assistant_messages ON DELETE CASCADE, details TEXT NOT NULL)"),
        QStringLiteral(R"(CREATE TABLE personal_tasks(
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects, title TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('todo','doing','done')), priority INTEGER NOT NULL DEFAULT 2,
            deadline TEXT NOT NULL DEFAULT '', parent TEXT REFERENCES personal_tasks, dependency TEXT REFERENCES personal_tasks,
            criteria TEXT NOT NULL DEFAULT '', recurrence INTEGER NOT NULL DEFAULT 0, remind INTEGER NOT NULL DEFAULT 0,
            removed INTEGER NOT NULL DEFAULT 0, updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP))"),
        QStringLiteral("CREATE INDEX personal_task_scope ON personal_tasks(project_id,removed,status,deadline)"),
        QStringLiteral("CREATE TABLE task_events(id INTEGER PRIMARY KEY, task_id TEXT NOT NULL REFERENCES personal_tasks, event TEXT NOT NULL, occurred TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"),
        QStringLiteral("CREATE TABLE routines(project_id TEXT REFERENCES projects,kind TEXT, due TEXT NOT NULL, interval INTEGER NOT NULL CHECK(interval>0), remaining INTEGER NOT NULL, PRIMARY KEY(project_id,kind))"),
        QStringLiteral("CREATE TABLE notices(id INTEGER PRIMARY KEY, project_id TEXT REFERENCES projects, source TEXT, due TEXT, body TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(project_id,source,due))"),
        QStringLiteral("PRAGMA user_version=%1").arg(schemaVersion)
    };
    for (const QString& statement : changes) {
        QSqlQuery query(db);
        if (!query.exec(statement)) {
            m_lastError = QStringLiteral("Migration failed: %1. Original data preserved.").arg(query.lastError().text());
            db.rollback(); return false;
        }
    }
    if (!db.commit()) { m_lastError = db.lastError().text(); db.rollback(); return false; }
    return true;
}
