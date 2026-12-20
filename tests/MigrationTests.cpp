#include <QtTest>
#include <QSqlError>
#include <QSqlQuery>
#include <QSqlRecord>
#include <QTemporaryDir>

#include "core/AppConfig.h"
#include "database/DatabaseManager.h"

class MigrationTests final : public QObject {
    Q_OBJECT

    // These persisted v4 tables are independent of the current schema creator.
    // Omitted empty tables are filled by the normal IF NOT EXISTS migrations.
    void seedV4(bool lateConflict) {
        const QString connection = "migration_fixture";
        {
            QSqlDatabase db = QSqlDatabase::addDatabase("QSQLITE", connection);
            db.setDatabaseName(AppConfig::databasePath());
            QVERIFY2(db.open(),qPrintable(db.lastError().text()));
            QSqlQuery q(db);
            const QStringList seed{
                "PRAGMA user_version=4",
                R"(CREATE TABLE files(id INTEGER PRIMARY KEY AUTOINCREMENT,path TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,extension TEXT,mime_type TEXT,size_bytes INTEGER DEFAULT 0,
                    created_at TEXT,modified_at TEXT,indexed_at TEXT,status INTEGER DEFAULT 0,
                    technical_domain TEXT,subject TEXT,subtopic TEXT,location TEXT,source TEXT,
                    author TEXT,document_type TEXT,remarks TEXT,content_hash TEXT,removed_at TEXT))",
                "INSERT INTO files(id,path,name,extension) VALUES(7,'fixture.md','Fixture','md')",
                R"(CREATE TABLE passages(id INTEGER PRIMARY KEY,file_id INTEGER NOT NULL,ordinal INTEGER NOT NULL,
                    text TEXT NOT NULL,anchor_type TEXT NOT NULL DEFAULT 'text',page_number INTEGER,char_start INTEGER,
                    char_end INTEGER,time_start_ms INTEGER,locator TEXT,UNIQUE(file_id,ordinal)))",
                "INSERT INTO passages(id,file_id,ordinal,text) VALUES(8,7,0,'Preserved evidence')",
                "CREATE VIRTUAL TABLE passage_fts USING fts5(passage_id UNINDEXED,file_id UNINDEXED,content_text)",
                "INSERT INTO passage_fts VALUES(8,7,'Stale index')",
                R"(CREATE TABLE assistant_conversations(id TEXT PRIMARY KEY,title TEXT NOT NULL DEFAULT '',
                    provider_mode TEXT NOT NULL DEFAULT 'local',status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,updated_at TEXT NOT NULL))",
                "INSERT INTO assistant_conversations VALUES('c','Original chat','local','active','now','now')",
                R"(CREATE TABLE assistant_messages(id TEXT PRIMARY KEY,conversation_id TEXT NOT NULL REFERENCES
                    assistant_conversations ON DELETE CASCADE,sequence INTEGER NOT NULL,role TEXT NOT NULL,
                    status TEXT NOT NULL,content TEXT NOT NULL DEFAULT '',provider TEXT,model TEXT,
                    error_code TEXT,created_at TEXT NOT NULL,completed_at TEXT,UNIQUE(conversation_id,sequence)))",
                "INSERT INTO assistant_messages(id,conversation_id,sequence,role,status,content,created_at) VALUES('a','c',1,'assistant','completed','Original answer','now')",
                R"(CREATE TABLE assistant_memories(id TEXT PRIMARY KEY,suggestion_id TEXT UNIQUE REFERENCES
                    memory_suggestions ON DELETE SET NULL,memory_text TEXT NOT NULL,category TEXT NOT NULL DEFAULT 'preference',
                    provenance_json TEXT NOT NULL DEFAULT '{}',created_at TEXT NOT NULL,updated_at TEXT NOT NULL,deleted_at TEXT))",
                "INSERT INTO assistant_memories(id,memory_text,created_at,updated_at) VALUES('m','Approved memory','now','now')",
                "INSERT INTO assistant_memories(id,memory_text,created_at,updated_at,deleted_at) VALUES('d','Removed memory','now','now','now')"
            };
            for (const auto& sql : seed) QVERIFY2(q.exec(sql),qPrintable(q.lastError().text()));
            // This unrecognized table collides near the end of the upgrade,
            // after FTS rebuild, project creation and ALTER TABLE statements.
            if (lateConflict) {
                QVERIFY(q.exec("CREATE TABLE notices(data TEXT)"));
                QVERIFY(q.exec("INSERT INTO notices VALUES('Owner data')"));
            }
        }
        QSqlDatabase::removeDatabase(connection);
    }

    void checkFile(const QString& path, bool upgraded, bool conflict) {
        const QString connection = "migration_inspect";
        {
            QSqlDatabase db = QSqlDatabase::addDatabase("QSQLITE",connection);
            db.setConnectOptions("QSQLITE_OPEN_READONLY");
            db.setDatabaseName(path);
            QVERIFY2(db.open(),qPrintable(db.lastError().text()));
            const auto first = [&](const QString& sql) {
                QSqlQuery q(db);
                if (!q.exec(sql) || !q.next()) return QString();
                return q.value(0).toString();
            };
            QCOMPARE(first("PRAGMA quick_check"),QString("ok"));
            QCOMPARE(first("PRAGMA user_version").toInt(),upgraded ? DatabaseManager::schemaVersion : 4);
            QCOMPARE(first("SELECT name FROM files WHERE id=7"),QString("Fixture"));
            QCOMPARE(first("SELECT text FROM passages WHERE id=8"),QString("Preserved evidence"));
            QCOMPARE(first("SELECT content_text FROM passage_fts WHERE passage_id=8"),
                     upgraded ? QString("Preserved evidence") : QString("Stale index"));
            QCOMPARE(first("SELECT title FROM assistant_conversations WHERE id='c'"),QString("Original chat"));
            QCOMPARE(first("SELECT content FROM assistant_messages WHERE conversation_id='c'"),QString("Original answer"));
            QCOMPARE(first("SELECT memory_text FROM assistant_memories WHERE id='m'"),QString("Approved memory"));
            QCOMPARE(first("SELECT count(*) FROM assistant_memories").toInt(),2);
            QCOMPARE(db.tables().contains("projects"),upgraded);
            QCOMPARE(db.record("assistant_conversations").contains("project_id"),upgraded);
            QCOMPARE(db.record("assistant_memories").contains("expires"),upgraded);
            if (upgraded) {
                QCOMPARE(first("SELECT project_id FROM workspace_state"),QString("personal"));
                QCOMPARE(first("SELECT project_id FROM active_chats WHERE id='c'"),QString("personal"));
                QCOMPARE(first("SELECT COUNT(*) FROM available_memories").toInt(),1);
                QCOMPARE(first("SELECT id FROM available_memories"),QString("m"));
                QCOMPARE(first("SELECT id FROM scoped_files").toInt(),7);
            }
            if (conflict) QCOMPARE(first("SELECT data FROM notices"),QString("Owner data"));
        }
        QSqlDatabase::removeDatabase(connection);
    }
    void closeMain() {
        const auto name = DatabaseManager::instance().database().connectionName();
        DatabaseManager::instance().database().close();
        QSqlDatabase::removeDatabase(name);
    }
private slots:
    void migratePreservesV4_data() {
        QTest::addColumn<bool>("conflict");
        QTest::newRow("upgrade") << false;
        QTest::newRow("late rollback") << true;
    }
    void migratePreservesV4() {
        QFETCH(bool,conflict);
        QTemporaryDir profile;
        QVERIFY(profile.isValid());
        qputenv("ELLA_APP_DATA_DIR",profile.path().toUtf8());
        seedV4(conflict);
        auto& manager = DatabaseManager::instance();
        if (conflict) QTest::ignoreMessage(QtCriticalMsg,QRegularExpression("Library could not be opened.*Migration failed.*"));
        QCOMPARE(manager.initialize(),!conflict);
        if (conflict) QVERIFY(manager.lastError().contains("notices"));
        else closeMain();
        const auto backups = QDir(profile.path()).entryList({"ella.db.before-v*-*.sqlite"},QDir::Files);
        QCOMPARE(backups.size(),1);
        checkFile(profile.filePath(backups.first()),false,conflict);
        checkFile(AppConfig::databasePath(),!conflict,conflict);
        if (!conflict) {
            QVERIFY2(manager.initialize(),qPrintable(manager.lastError()));
            closeMain();
            checkFile(AppConfig::databasePath(),true,false);
            QCOMPARE(QDir(profile.path()).entryList({"ella.db.before-v*-*.sqlite"},QDir::Files),backups);
        }
    }
};

QTEST_GUILESS_MAIN(MigrationTests)
#include "MigrationTests.moc"
