#pragma once

#include <QSqlDatabase>
#include <QString>
#include <QVariantList>
#include <QVariantMap>

class AssistantRepository
{
public:
    explicit AssistantRepository(const QString& connectionName = QStringLiteral("secondbrain_connection"));

    QVariantList retrieveGrounding(const QString& prompt, int limit = 12, QString* error = nullptr, qint64 fileId = -1) const;
    QVariantMap beginTurn(const QString& prompt, const QString& providerMode,
                          const QString& conversationId = QString(), QString* error = nullptr) const;
    bool completeTurn(const QString& assistantMessageId, const QString& answer,
                      const QString& provider, const QString& model,
                      const QVariantList& citedExcerptIds, const QVariantList& suppliedContexts,
                      QString* error = nullptr, const QVariantMap& details = {}) const;
    bool terminateTurn(const QString& assistantMessageId, const QString& status,
                       const QString& partialContent, const QString& errorCode,
                       QString* error = nullptr) const;
    QVariantList conversations() const;
    QVariantList messages(const QString& conversationId) const;
    QVariantList memorySuggestions() const;
    QVariantList memories() const;
    QVariantList approvedMemories(int limit = 10) const;
    QVariantList recentHistory(const QString& conversationId) const;
    bool suggestMemory(const QString& messageId, const QString& text, const QString& category,
                       const QString& rationale, QString* error = nullptr) const;
    bool reviewMemorySuggestion(const QString& suggestionId, bool approve, QString* error = nullptr) const;
    bool updateMemory(const QString& memoryId, const QString& text, const QString& category,
                      QString* error = nullptr) const;
    bool deleteMemory(const QString& memoryId, QString* error = nullptr) const;
    QVariantList executionDrafts(const QString& conversationId) const;
    bool createExecutionDraft(const QString& messageId, const QString& objective,
                              const QString& rationale, QString* error = nullptr) const;
    QVariantMap handoffExecutionDraft(const QString& draftId, QString* error = nullptr) const;
    QVariantList activity(int limit = 100) const;
    int recoverIncompleteTurns(QString* error = nullptr) const;

private:
    QSqlDatabase database() const;
    static QString nowUtc();
    static QString newId(const QString& prefix);
    static QString excerptHash(const QString& text);
    static void setError(QString* target, const QString& value);
    static bool recordActivity(QSqlDatabase db,const QString& kind,const QString& conversationId,
                               const QString& entityId,const QVariantMap& safeMetadata,QString* error);
    QString m_connectionName;
};
