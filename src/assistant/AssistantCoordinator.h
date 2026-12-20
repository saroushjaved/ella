#pragma once

#include "AssistantRepository.h"
#include <QObject>
#include <QVariantList>

class AssistantService;

class AssistantCoordinator final : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString currentConversationId READ currentConversationId NOTIFY conversationChanged)
    Q_PROPERTY(QVariantList conversations READ conversations NOTIFY conversationsChanged)
    Q_PROPERTY(QVariantList messages READ messages NOTIFY conversationChanged)
    Q_PROPERTY(QVariantMap preferences READ preferences NOTIFY preferencesChanged)
    Q_PROPERTY(QString status READ status NOTIFY statusChanged)
    Q_PROPERTY(bool active READ active NOTIFY statusChanged)
    Q_PROPERTY(QVariantList memorySuggestions READ memorySuggestions NOTIFY memoryChanged)
    Q_PROPERTY(QVariantList memories READ memories NOTIFY memoryChanged)
    Q_PROPERTY(QVariantList executionDrafts READ executionDrafts NOTIFY draftsChanged)
    Q_PROPERTY(QVariantList activity READ activity NOTIFY activityChanged)
public:
    explicit AssistantCoordinator(AssistantService* service, QObject* parent=nullptr, bool allowSimulationForTests=false);
    QString currentConversationId() const { return m_conversationId; }
    QVariantList conversations() const { return m_repository.conversations(); }
    QVariantList messages() const { return m_repository.messages(m_conversationId); }
    QString status() const { return m_status; }
    bool active() const { return !m_assistantMessageId.isEmpty(); }
    QVariantList memorySuggestions() const { return m_repository.memorySuggestions(); }
    QVariantList memories() const { return m_repository.memories(); }
    QVariantList executionDrafts() const { return m_repository.executionDrafts(m_conversationId); }
    QVariantList activity() const { return m_repository.activity(); }
    QVariantMap preferences() const;
    Q_INVOKABLE QVariantMap classify(const QString &prompt) const;
    Q_INVOKABLE QVariantList searchChats(const QString &term,bool archived) const {return m_repository.conversations(term,archived);}
    Q_INVOKABLE bool changeConversation(const QString &id,const QString &title,bool archived);
    Q_INVOKABLE QString summary() const {return m_repository.digest(m_conversationId);}
    Q_INVOKABLE bool setExpiry(const QString &id,const QString &date);
    Q_INVOKABLE bool askDocuments(const QString &prompt,const QVariantList &files);
    Q_INVOKABLE QString renderAnswer(const QString &answer) const;
    void projectChanged();
    Q_INVOKABLE bool savePreferences(const QVariantMap& preferences);
    Q_INVOKABLE bool submit(const QString& text,const QString& intent);
    Q_INVOKABLE bool ask(const QString& prompt);
    Q_INVOKABLE void cancel();
    Q_INVOKABLE void openConversation(const QString& conversationId);
    Q_INVOKABLE void newConversation();
    Q_INVOKABLE bool suggestMemory(const QString& messageId,const QString& text,const QString& category,const QString& rationale);
    Q_INVOKABLE bool reviewMemorySuggestion(const QString& suggestionId,bool approve);
    Q_INVOKABLE bool createPersonalMemory(const QString &project,const QString &text,const QString &category);
    Q_INVOKABLE bool updateMemory(const QString& memoryId,const QString& text,const QString& category);
    Q_INVOKABLE bool deleteMemory(const QString& memoryId);
    Q_INVOKABLE QVariantMap handoffExecutionDraft(const QString& draftId);
signals:
    void conversationChanged();
    void conversationsChanged();
    void statusChanged();
    void preferencesChanged();
    void memoryChanged();
    void draftsChanged();
    void activityChanged();
private slots:
    void assistantStateChanged();
private:
    bool submitQuestion(const QString& prompt, const QString& intent);
    bool rejectTurn(const QString& message);
    void finishFailed(const QString& status, const QString& code, const QString& message);
    AssistantService* m_service;
    AssistantRepository m_repository;
    QString m_conversationId,m_assistantMessageId,m_status;
    QVariantList m_contexts,m_selectedFiles;
    QVariantMap m_turnDetails;
    bool m_allowSimulationForTests=false;
};
