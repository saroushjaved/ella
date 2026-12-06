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
    Q_INVOKABLE bool submit(const QString& text,const QString& intent);
    Q_INVOKABLE bool ask(const QString& prompt);
    Q_INVOKABLE void cancel();
    Q_INVOKABLE void openConversation(const QString& conversationId);
    Q_INVOKABLE void newConversation();
    Q_INVOKABLE bool suggestMemory(const QString& messageId,const QString& text,const QString& category,const QString& rationale);
    Q_INVOKABLE bool reviewMemorySuggestion(const QString& suggestionId,bool approve);
    Q_INVOKABLE bool updateMemory(const QString& memoryId,const QString& text,const QString& category);
    Q_INVOKABLE bool deleteMemory(const QString& memoryId);
    Q_INVOKABLE QVariantMap handoffExecutionDraft(const QString& draftId);
signals:
    void conversationChanged();
    void conversationsChanged();
    void statusChanged();
    void memoryChanged();
    void draftsChanged();
    void activityChanged();
private slots:
    void assistantStateChanged();
private:
    void finishFailed(const QString& status, const QString& code, const QString& message);
    AssistantService* m_service;
    AssistantRepository m_repository;
    QString m_conversationId,m_assistantMessageId,m_status;
    QVariantList m_contexts;
    bool m_allowSimulationForTests=false;
};
