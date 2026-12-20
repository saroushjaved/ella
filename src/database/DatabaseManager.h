#pragma once

#include <QSqlDatabase>
#include <QString>

class DatabaseManager
{
public:
    static constexpr int schemaVersion = 5;
    static DatabaseManager& instance();
    // Runs the startup checks and any migrations against an isolated staged copy.
    static bool prepareRestore(const QString& stagingPath, QString* error);

    bool initialize();
    QSqlDatabase database() const;
    QString lastError() const;

private:
    DatabaseManager() = default;
    bool openConnection();
    void closeConnection();
    bool validateIntegrity();
    bool pruneCorruptedIndexRows();
    bool createTables();
    bool migrate();

    QString m_connectionName = "secondbrain_connection";
    QString m_restorePath;
    QString m_lastError;
};
