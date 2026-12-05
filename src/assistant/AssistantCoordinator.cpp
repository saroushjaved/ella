#include "AssistantCoordinator.h"
#include "AssistantService.h"

AssistantCoordinator::AssistantCoordinator(AssistantService* service,QObject* parent,bool allowSimulationForTests):QObject(parent),m_service(service),m_allowSimulationForTests(allowSimulationForTests)
{
    Q_ASSERT(m_service);connect(m_service,&AssistantService::requestStateChanged,this,&AssistantCoordinator::assistantStateChanged);
}
bool AssistantCoordinator::ask(const QString& prompt)
{
    if(active()||!m_service->available()){m_status=QStringLiteral("Wait for the configured assistant to become ready.");emit statusChanged();return false;}
    const QString configuredMode=m_service->configuration().value(QStringLiteral("mode")).toString();const QString mode=configuredMode==QStringLiteral("simulation")&&m_allowSimulationForTests?QStringLiteral("local"):configuredMode;
    if(mode!=QStringLiteral("local")&&mode!=QStringLiteral("cloud")){m_status=QStringLiteral("Choose a local or cloud assistant provider before asking a question.");emit statusChanged();return false;}
    QString error;m_contexts=m_repository.retrieveGrounding(prompt,12,&error);
    if(!error.isEmpty()||m_contexts.isEmpty()){m_status=error.isEmpty()?QStringLiteral("No indexed passage matched this question. Add or index relevant sources first."):error;emit statusChanged();return false;}
    const QVariantMap turn=m_repository.beginTurn(prompt,mode,m_conversationId,&error);
    if(turn.isEmpty()){m_status=QStringLiteral("Could not save the assistant turn: %1").arg(error);emit statusChanged();return false;}
    m_conversationId=turn.value(QStringLiteral("conversationId")).toString();m_assistantMessageId=turn.value(QStringLiteral("assistantMessageId")).toString();
    emit conversationChanged();emit conversationsChanged();
    if(!m_service->sendPrompt(prompt,m_contexts,{})){finishFailed(QStringLiteral("failed"),QStringLiteral("dispatch_failed"),QStringLiteral("The configured assistant could not accept the saved turn."));return false;}
    m_status=QStringLiteral("Answering from %1 indexed source passage(s)…").arg(m_contexts.size());emit statusChanged();return true;
}
void AssistantCoordinator::cancel(){if(active())m_service->cancel();}
void AssistantCoordinator::openConversation(const QString& conversationId){if(active())return;for(const QVariant& raw:m_repository.conversations())if(raw.toMap().value(QStringLiteral("id")).toString()==conversationId){m_conversationId=conversationId;emit conversationChanged();return;}}
void AssistantCoordinator::newConversation(){if(active())return;m_conversationId.clear();emit conversationChanged();}
void AssistantCoordinator::finishFailed(const QString& status,const QString& code,const QString& message)
{
    QString error;m_repository.terminateTurn(m_assistantMessageId,status,m_service->answerText(),code,&error);m_assistantMessageId.clear();m_contexts.clear();m_status=error.isEmpty()?message:QStringLiteral("%1 Persistence error: %2").arg(message,error);emit conversationChanged();emit conversationsChanged();emit statusChanged();
}
void AssistantCoordinator::assistantStateChanged()
{
    if(!active())return;const QString state=m_service->requestState();
    if(state==QStringLiteral("succeeded")){
        QVariantList ids;for(const QVariant& raw:m_service->citations())ids<<raw.toMap().value(QStringLiteral("excerptId"));QString error;
        if(!m_repository.completeTurn(m_assistantMessageId,m_service->answerText(),m_service->responseProvider(),m_service->responseModel(),ids,m_contexts,&error)){finishFailed(QStringLiteral("failed"),QStringLiteral("persistence_failed"),QStringLiteral("The answer could not be validated and saved."));return;}
        m_assistantMessageId.clear();m_contexts.clear();m_status=QStringLiteral("Grounded answer saved.");emit conversationChanged();emit conversationsChanged();emit statusChanged();
    }else if(state==QStringLiteral("cancelled"))finishFailed(QStringLiteral("interrupted"),QStringLiteral("cancelled"),QStringLiteral("Answer cancelled and partial output saved."));
    else if(state==QStringLiteral("failed"))finishFailed(QStringLiteral("failed"),QStringLiteral("provider_failed"),QStringLiteral("Assistant request failed and the turn was saved."));
}
