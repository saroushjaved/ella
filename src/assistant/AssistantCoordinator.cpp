#include "AssistantCoordinator.h"
#include "AssistantService.h"
#include "core/AppConfig.h"
#include <QDir>
#include <QRegularExpression>
#include <QSettings>
#include <algorithm>
#include <utility>

AssistantCoordinator::AssistantCoordinator(AssistantService* service,QObject* parent,bool allowSimulationForTests):QObject(parent),m_service(service),m_allowSimulationForTests(allowSimulationForTests)
{
    Q_ASSERT(m_service);QString recoveryError;const int recovered=m_repository.recoverIncompleteTurns(&recoveryError);if(recovered>0)m_status=QStringLiteral("Recovered %1 interrupted assistant turn(s) after restart.").arg(recovered);else if(recovered<0)m_status=QStringLiteral("Assistant recovery failed: %1").arg(recoveryError);connect(m_service,&AssistantService::requestStateChanged,this,&AssistantCoordinator::assistantStateChanged);
}
namespace {
QString preferenceFile()
{
    return QDir(AppConfig::appDataDirectory()).filePath(QStringLiteral("assistant-preferences.ini"));
}

const QVariantMap defaultPreferences{
    {"displayName", "Soroush"}, {"tone", "warm"}, {"length", "balanced"},
    {"language", "auto"}, {"route", "auto"}
};

bool validPreferences(const QVariantMap& value)
{
    const QString displayName = value.value("displayName").toString();
    return !displayName.trimmed().isEmpty() && displayName.size() <= 64
        && !displayName.contains(QRegularExpression(QStringLiteral("[\\r\\n]")))
        && QStringList{"warm","formal","direct"}.contains(value.value("tone").toString())
        && QStringList{"balanced","short","detailed"}.contains(value.value("length").toString())
        && QStringList{"auto","en","fa"}.contains(value.value("language").toString())
        && QStringList{"auto","local","hybrid"}.contains(value.value("route").toString());
}
}

QVariantMap AssistantCoordinator::preferences() const
{
    QSettings settings(preferenceFile(), QSettings::IniFormat);
    QVariantMap values = defaultPreferences;
    for (auto it = values.begin(); it != values.end(); ++it)
        it.value() = settings.value(it.key(), it.value());
    return validPreferences(values) ? values : defaultPreferences;
}

bool AssistantCoordinator::savePreferences(const QVariantMap& value)
{
    if (!validPreferences(value)) return rejectTurn("These assistant preferences are invalid.");
    QSettings settings(preferenceFile(), QSettings::IniFormat);
    for (const auto& key : defaultPreferences.keys())
        settings.setValue(key, value.value(key));
    settings.sync();
    if (settings.status() != QSettings::NoError) return rejectTurn("Could not save assistant preferences.");
    emit preferencesChanged();
    return true;
}

bool AssistantCoordinator::rejectTurn(const QString& message)
{
    m_status = message;
    emit statusChanged();
    return false;
}

bool AssistantCoordinator::ask(const QString& prompt)
{
    return submitQuestion(prompt, "library");
}

bool AssistantCoordinator::submitQuestion(const QString& prompt, const QString& requestedIntent)
{
    if (active()) return rejectTurn("Wait for the current answer before sending another question.");
    const QString clean = prompt.trimmed();
    if (clean.isEmpty() || clean.size() > 8192) return rejectTurn("Enter a question of up to 8,192 characters.");

    static const QRegularExpression remember(QStringLiteral(R"(^remember(?:\s+that)?\s+(.+)$)"),
        QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression recall(QStringLiteral(R"(\bwhat (?:do you remember|have you saved)(?: about me)?\b)"),
        QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression documents(QStringLiteral(
        R"(\b(pdf|document|library|citation|indexed|source passage|which page|my .*report)\b|\.(txt|md|docx)\b)"),
        QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression reference(QStringLiteral(R"(\b(which page|cite that|where does it say)\b)"),
        QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression unclear(QStringLiteral(R"(^\s*(summarize|explain|review) (it|that)[.!?]?\s*$)"),
        QRegularExpression::CaseInsensitiveOption);

    const auto memoryRequest = remember.match(clean);
    const bool recallRequest = recall.match(clean).hasMatch();
    const bool localMemory = requestedIntent != "library" && (memoryRequest.hasMatch() || recallRequest);
    if (localMemory && memoryRequest.captured(1).size() > 1024)
        return rejectTurn("Memory suggestions can contain up to 1,024 characters.");

    const QVariantList history = m_repository.recentHistory(m_conversationId);
    const QString intent = requestedIntent == "auto"
        ? (documents.match(clean).hasMatch() && !localMemory ? "library" : "chat") : requestedIntent;
    if (requestedIntent == "auto" && history.isEmpty() && unclear.match(clean).hasMatch())
        return rejectTurn("What would you like me to look at? Name a source or paste the text.");

    const QString configured = m_service->configuration().value("mode").toString();
    const bool simulation = configured == "simulation" && m_allowSimulationForTests;
    if (!localMemory && (!m_service->available() || (configured == "simulation" && !simulation)))
        return rejectTurn("Choose an assistant provider or wait for it to become ready.");
    const QString storageMode = configured == "cloud" || configured == "hybrid" ? "cloud" : "local";

    QString error;
    m_contexts.clear();
    if (intent == "library") {
        QString query = clean;
        qint64 fileId = -1;
        if (reference.match(clean).hasMatch()) {
            const auto prior = messages();
            for (qsizetype i = prior.size() - 1; i > 0; --i) {
                const auto citations = prior[i].toMap().value("citations").toList();
                if (!citations.isEmpty()) {
                    fileId = citations.first().toMap().value("fileId").toLongLong();
                    query = prior[i - 1].toMap().value("content").toString();
                    break;
                }
            }
            if (fileId < 0) return rejectTurn("Which source should I check? Give me its name or ask a Library question first.");
        }
        m_contexts = m_repository.retrieveGrounding(query, 2, &error, fileId);
        if (!error.isEmpty()) return rejectTurn("Library search failed. Try the question again.");
        if (m_contexts.isEmpty())
            return rejectTurn("No indexed passage matched. Search or add the source, or switch to Chat.");
    }

    QVariantList memoryContext;
    const auto words = clean.toCaseFolded().split(QRegularExpression(QStringLiteral("[^\\p{L}\\p{N}]+")), Qt::SkipEmptyParts);
    for (const auto& raw : m_repository.memories()) {
        const auto item = raw.toMap();
        const auto value = item.value("text").toString().toCaseFolded();
        const int score = std::count_if(words.cbegin(), words.cend(), [&](const QString& word) {
            return word.size() > 3 && value.contains(word);
        });
        if (score > 0 || item.value("category") == "preference" || item.value("category") == "profile")
            memoryContext.append(QVariantMap{{"id",item.value("id")},{"category",item.value("category")},
                                            {"text",item.value("text")},{"score",score}});
    }
    std::stable_sort(memoryContext.begin(), memoryContext.end(), [](const QVariant& lhs, const QVariant& rhs) {
        return lhs.toMap().value("score").toInt() > rhs.toMap().value("score").toInt();
    });
    memoryContext = memoryContext.mid(0, intent == "library" ? 2 : 5);
    for (auto& entry : memoryContext) {
        auto item = entry.toMap();
        item.remove("score");
        entry = item;
    }

    const auto prefs = preferences();
    const QString route = (configured == "hybrid" || configured == "cloud") ? prefs.value("route").toString() : "local";
    const QVariantMap style{{"tone",prefs.value("tone")},{"length",prefs.value("length")},{"language",prefs.value("language")}};
    const QVariantMap options{{"intent",intent},{"route",route},{"history",history},{"style",style}};
    m_turnDetails = {{"intent",intent},{"route",route},{"configuredMode",configured}};
    const auto turn = m_repository.beginTurn(clean, storageMode, m_conversationId, &error);
    if (turn.isEmpty()) return rejectTurn("Could not save the assistant turn.");
    m_conversationId = turn.value("conversationId").toString();
    m_assistantMessageId = turn.value("assistantMessageId").toString();
    emit conversationChanged();
    emit conversationsChanged();
    emit activityChanged();

    if (localMemory) {
        QString answer = "Open Memory to review the suggestion. It becomes an approved memory when you approve it.";
        if (recallRequest) {
            QStringList saved;
            for (const auto& entry : m_repository.memories()) {
                if (saved.size() == 12) break;
                saved << QStringLiteral("• %1").arg(entry.toMap().value("text").toString());
            }
            answer = saved.isEmpty() ? QStringLiteral("I have no approved memories yet.")
                : QStringLiteral("Here is what I have saved in approved memory:\n\n%1\n\nOpen Memory to see and manage all records.").arg(saved.join('\n'));
        }
        m_turnDetails.insert("route", "local");
        m_turnDetails.insert("reason", "memory");
        if (!m_repository.completeTurn(m_assistantMessageId, answer, "local", "ELLA memory", {}, {}, &error, m_turnDetails)) {
            finishFailed("failed", "persistence_failed", "Could not record the memory request.");
            return false;
        }
        const QString id = std::exchange(m_assistantMessageId, {});
        const bool saved = recallRequest || suggestMemory(id, memoryRequest.captured(1), "preference", "Explicit request");
        if (!saved) rejectTurn("Could not create the memory suggestion. Please try again.");
        emit conversationChanged();
        emit conversationsChanged();
        emit statusChanged();
        return saved;
    }
    if (!m_service->sendTurn(clean, m_contexts, memoryContext, options)) {
        if (active()) finishFailed("failed", "dispatch_failed", m_service->statusMessage());
        return false;
    }
    return true;
}
bool AssistantCoordinator::submit(const QString& text,const QString& intent)
{
    if(intent==QStringLiteral("assistant"))return ask(text);if(intent=="auto"||intent=="chat"||intent=="library")return submitQuestion(text,intent);if(intent!=QStringLiteral("execution")){m_status=QStringLiteral("Unknown assistant intent.");emit statusChanged();return false;}if(active()){m_status=QStringLiteral("Wait for the active answer before preparing a draft.");emit statusChanged();return false;}QString provenance;const QVariantList current=m_repository.messages(m_conversationId);for(auto it=current.crbegin();it!=current.crend();++it){const QVariantMap item=it->toMap();if(item.value(QStringLiteral("role")).toString()==QStringLiteral("assistant")&&item.value(QStringLiteral("status")).toString()==QStringLiteral("completed")&&!item.value("citations").toList().isEmpty()){provenance=item.value(QStringLiteral("id")).toString();break;}}QString error;const bool ok=!provenance.isEmpty()&&m_repository.createExecutionDraft(provenance,text,QStringLiteral("Explicit user-selected execution intent"),&error);m_status=ok?QStringLiteral("Execution draft saved. Review it before opening the Execution lab."):(provenance.isEmpty()?QStringLiteral("Ask a grounded question first; a completed answer is required as execution-draft provenance."):error);if(ok){emit draftsChanged();emit activityChanged();}emit statusChanged();return ok;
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
    if (state == "running" || state == "cancelling") {
        m_status = m_service->statusMessage();
        emit statusChanged();
        return;
    }
    if(state==QStringLiteral("succeeded")){
        QVariantList ids;for(const QVariant& raw:m_service->citations())ids<<raw.toMap().value(QStringLiteral("excerptId"));QString error;
        const auto responseMetadata = m_service->turnMetadata();
        for (auto it = responseMetadata.cbegin(); it != responseMetadata.cend(); ++it) m_turnDetails.insert(it.key(), it.value());
        m_turnDetails.insert("route", m_service->responseProvider());
        if(!m_repository.completeTurn(m_assistantMessageId,m_service->answerText(),m_service->responseProvider(),m_service->responseModel(),ids,m_contexts,&error,m_turnDetails)){finishFailed(QStringLiteral("failed"),QStringLiteral("persistence_failed"),QStringLiteral("The answer could not be validated and saved."));return;}
        m_assistantMessageId.clear();m_contexts.clear();m_status=m_turnDetails.value("intent")=="library" ? QStringLiteral("Grounded answer saved.") : QStringLiteral("Answer saved.");emit conversationChanged();emit conversationsChanged();emit activityChanged();emit statusChanged();
    }else if(state==QStringLiteral("cancelled"))finishFailed(QStringLiteral("interrupted"),QStringLiteral("cancelled"),QStringLiteral("Answer cancelled and partial output saved."));
    else if(state==QStringLiteral("failed"))finishFailed(QStringLiteral("failed"),QStringLiteral("provider_failed"),m_service->statusMessage());
}
