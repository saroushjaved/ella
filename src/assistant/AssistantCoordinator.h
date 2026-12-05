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
public:
    explicit AssistantCoordinator(AssistantService* service, QObject* parent=nullptr, bool allowSimulationForTests=false);
    QString currentConversationId() const { return m_conversationId; }
    QVariantList conversations() const { return m_repository.conversations(); }
    QVariantList messages() const { return m_repository.messages(m_conversationId); }
    QString status() const { return m_status; }
    bool active() const { return !m_assistantMessageId.isEmpty(); }
    Q_INVOKABLE bool ask(const QString& prompt);
    Q_INVOKABLE void cancel();
    Q_INVOKABLE void openConversation(const QString& conversationId);
    Q_INVOKABLE void newConversation();
signals:
    void conversationChanged();
    void conversationsChanged();
    void statusChanged();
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
