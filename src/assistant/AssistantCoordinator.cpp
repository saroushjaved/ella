#include "AssistantCoordinator.h"
#include "AssistantService.h"

AssistantCoordinator::AssistantCoordinator(AssistantService* service,QObject* parent,bool allowSimulationForTests):QObject(parent),m_service(service),m_allowSimulationForTests(allowSimulationForTests)
{
    Q_ASSERT(m_service);QString recoveryError;const int recovered=m_repository.recoverIncompleteTurns(&recoveryError);if(recovered>0)m_status=QStringLiteral("Recovered %1 interrupted assistant turn(s) after restart.").arg(recovered);else if(recovered<0)m_status=QStringLiteral("Assistant recovery failed: %1").arg(recoveryError);connect(m_service,&AssistantService::requestStateChanged,this,&AssistantCoordinator::assistantStateChanged);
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
    emit conversationChanged();emit conversationsChanged();emit activityChanged();
    if(!m_service->sendPrompt(prompt,m_contexts,m_repository.approvedMemories())){finishFailed(QStringLiteral("failed"),QStringLiteral("dispatch_failed"),QStringLiteral("The configured assistant could not accept the saved turn."));return false;}
    m_status=QStringLiteral("Answering from %1 indexed source passage(s)…").arg(m_contexts.size());emit statusChanged();return true;
}
bool AssistantCoordinator::submit(const QString& text,const QString& intent)
{
    if(intent==QStringLiteral("assistant"))return ask(text);if(intent!=QStringLiteral("execution")){m_status=QStringLiteral("Unknown assistant intent.");emit statusChanged();return false;}if(active()){m_status=QStringLiteral("Wait for the active answer before preparing a draft.");emit statusChanged();return false;}QString provenance;const QVariantList current=m_repository.messages(m_conversationId);for(auto it=current.crbegin();it!=current.crend();++it){const QVariantMap item=it->toMap();if(item.value(QStringLiteral("role")).toString()==QStringLiteral("assistant")&&item.value(QStringLiteral("status")).toString()==QStringLiteral("completed")){provenance=item.value(QStringLiteral("id")).toString();break;}}QString error;const bool ok=!provenance.isEmpty()&&m_repository.createExecutionDraft(provenance,text,QStringLiteral("Explicit user-selected execution intent"),&error);m_status=ok?QStringLiteral("Execution draft saved. Review it before opening the Execution lab."):(provenance.isEmpty()?QStringLiteral("Ask a grounded question first; a completed answer is required as execution-draft provenance."):error);if(ok){emit draftsChanged();emit activityChanged();}emit statusChanged();return ok;
}
void AssistantCoordinator::cancel(){if(active())m_service->cancel();}
void AssistantCoordinator::openConversation(const QString& conversationId){if(active())return;for(const QVariant& raw:m_repository.conversations())if(raw.toMap().value(QStringLiteral("id")).toString()==conversationId){m_conversationId=conversationId;emit conversationChanged();return;}}
void AssistantCoordinator::newConversation(){if(active())return;m_conversationId.clear();emit conversationChanged();}
bool AssistantCoordinator::suggestMemory(const QString& messageId,const QString& text,const QString& category,const QString& rationale){QString error;const bool ok=m_repository.suggestMemory(messageId,text,category,rationale,&error);m_status=ok?QStringLiteral("Memory suggestion saved for review."):error;if(ok)emit memoryChanged();emit statusChanged();return ok;}
bool AssistantCoordinator::reviewMemorySuggestion(const QString& suggestionId,bool approve){QString error;const bool ok=m_repository.reviewMemorySuggestion(suggestionId,approve,&error);m_status=ok?(approve?QStringLiteral("Memory approved."):QStringLiteral("Memory suggestion rejected.")):error;if(ok)emit memoryChanged();emit statusChanged();return ok;}
bool AssistantCoordinator::updateMemory(const QString& memoryId,const QString& text,const QString& category){QString error;const bool ok=m_repository.updateMemory(memoryId,text,category,&error);m_status=ok?QStringLiteral("Memory updated."):error;if(ok)emit memoryChanged();emit statusChanged();return ok;}
bool AssistantCoordinator::deleteMemory(const QString& memoryId){QString error;const bool ok=m_repository.deleteMemory(memoryId,&error);m_status=ok?QStringLiteral("Memory deleted."):error;if(ok)emit memoryChanged();emit statusChanged();return ok;}
QVariantMap AssistantCoordinator::handoffExecutionDraft(const QString& draftId){QString error;const QVariantMap draft=m_repository.handoffExecutionDraft(draftId,&error);m_status=draft.isEmpty()?error:QStringLiteral("Draft handed to the Execution lab for separate review and confirmation.");if(!draft.isEmpty()){emit draftsChanged();emit activityChanged();}emit statusChanged();return draft;}
void AssistantCoordinator::finishFailed(const QString& status,const QString& code,const QString& message)
{
    QString error;m_repository.terminateTurn(m_assistantMessageId,status,m_service->answerText(),code,&error);m_assistantMessageId.clear();m_contexts.clear();m_status=error.isEmpty()?message:QStringLiteral("%1 Persistence error: %2").arg(message,error);emit conversationChanged();emit conversationsChanged();emit activityChanged();emit statusChanged();
}
void AssistantCoordinator::assistantStateChanged()
{
    if(!active())return;const QString state=m_service->requestState();
    if(state==QStringLiteral("succeeded")){
        QVariantList ids;for(const QVariant& raw:m_service->citations())ids<<raw.toMap().value(QStringLiteral("excerptId"));QString error;
        if(!m_repository.completeTurn(m_assistantMessageId,m_service->answerText(),m_service->responseProvider(),m_service->responseModel(),ids,m_contexts,&error)){finishFailed(QStringLiteral("failed"),QStringLiteral("persistence_failed"),QStringLiteral("The answer could not be validated and saved."));return;}
        m_assistantMessageId.clear();m_contexts.clear();m_status=QStringLiteral("Grounded answer saved.");emit conversationChanged();emit conversationsChanged();emit activityChanged();emit statusChanged();
    }else if(state==QStringLiteral("cancelled"))finishFailed(QStringLiteral("interrupted"),QStringLiteral("cancelled"),QStringLiteral("Answer cancelled and partial output saved."));
    else if(state==QStringLiteral("failed"))finishFailed(QStringLiteral("failed"),QStringLiteral("provider_failed"),QStringLiteral("Assistant request failed and the turn was saved."));
}
