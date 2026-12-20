#include "AssistantRepository.h"

#include <QCryptographicHash>
#include <QDateTime>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRegularExpression>
#include <QSet>
#include <QSqlError>
#include <QSqlQuery>
#include <QUuid>

namespace {
constexpr int MaxPromptChars = 8192;
constexpr int MaxExcerptChars = 4096;
constexpr int MaxAnswerChars = 16384;
constexpr int MaxExcerpts = 12;

// Keep the transcript intact. Prior answers that depended on a revoked, expired or
// superseded memory are not a current source of facts for the next model turn.
QString contextAnswer(const QSqlQuery &turn, const QSqlDatabase &db)
{
    const auto omitted = QStringLiteral("[Earlier reply omitted because its memory changed or expired.]");
    const auto details = turn.value(2);
    if (details.isNull()) return turn.value(1).toString();
    const auto trace = QJsonDocument::fromJson(details.toByteArray());
    if (!trace.isObject()) return omitted;
    const auto inputs = trace.toVariant().toMap().value("inputs").toStringList();
    QSqlQuery memory(db);
    for (const auto &id : inputs) {
        if (!id.startsWith("memory-")) continue;
        memory.prepare("SELECT 1 FROM available_memories WHERE id=? AND updated_at<=?");
        memory.addBindValue(id);
        memory.addBindValue(turn.value(3));
        if (!memory.exec() || !memory.next()) return omitted;
    }
    return turn.value(1).toString();
}
}

AssistantRepository::AssistantRepository(const QString& connectionName) : m_connectionName(connectionName) {}
QSqlDatabase AssistantRepository::database() const { return QSqlDatabase::database(m_connectionName); }
QString AssistantRepository::nowUtc() { return QDateTime::currentDateTimeUtc().toString(Qt::ISODateWithMs); }
QString AssistantRepository::newId(const QString& prefix) { return prefix + QStringLiteral("-") + QUuid::createUuid().toString(QUuid::WithoutBraces); }
QString AssistantRepository::excerptHash(const QString& text) { return QString::fromLatin1(QCryptographicHash::hash(text.toUtf8(), QCryptographicHash::Sha256).toHex()); }
void AssistantRepository::setError(QString* target, const QString& value) { if (target) *target = value; }
bool AssistantRepository::recordActivity(QSqlDatabase db,const QString& kind,const QString& conversationId,const QString& entityId,const QVariantMap& safeMetadata,QString* error)
{
    static const QRegularExpression safeKind(QStringLiteral("^[a-z_]{1,64}$"));if(!safeKind.match(kind).hasMatch()){setError(error,QStringLiteral("Invalid assistant activity kind."));return false;}const QByteArray metadata=QJsonDocument::fromVariant(safeMetadata).toJson(QJsonDocument::Compact);if(metadata.size()>2048){setError(error,QStringLiteral("Assistant activity metadata is oversized."));return false;}QSqlQuery insert(db);insert.prepare(QStringLiteral("INSERT INTO assistant_activity(kind,conversation_id,entity_id,safe_metadata_json,created_at) VALUES(?,?,?,?,?)"));insert.addBindValue(kind);insert.addBindValue(conversationId.isEmpty()?QVariant():QVariant(conversationId));insert.addBindValue(entityId.isEmpty()?QVariant():QVariant(entityId));insert.addBindValue(QString::fromUtf8(metadata));insert.addBindValue(nowUtc());if(!insert.exec()){setError(error,insert.lastError().text());return false;}return true;
}

int AssistantRepository::recoverIncompleteTurns(QString* error) const
{
    if(error)error->clear();QSqlDatabase db=database();if(!db.transaction()){setError(error,db.lastError().text());return -1;}QSqlQuery pending(db);if(!pending.exec(QStringLiteral("SELECT id,conversation_id FROM assistant_messages WHERE role='assistant' AND status IN ('pending','streaming') ORDER BY created_at,id"))){db.rollback();setError(error,pending.lastError().text());return -1;}QList<QPair<QString,QString>> rows;while(pending.next())rows.append({pending.value(0).toString(),pending.value(1).toString()});const QString timestamp=nowUtc();for(const auto& row:rows){QSqlQuery update(db);update.prepare(QStringLiteral("UPDATE assistant_messages SET status='interrupted',error_code='app_restart',completed_at=? WHERE id=? AND status IN ('pending','streaming')"));update.addBindValue(timestamp);update.addBindValue(row.first);if(!update.exec()||!recordActivity(db,QStringLiteral("turn_recovered"),row.second,row.first,{{QStringLiteral("reason"),QStringLiteral("app_restart")}},error)){db.rollback();if(error&&error->isEmpty())setError(error,update.lastError().text());return -1;}}if(!db.commit()){db.rollback();setError(error,db.lastError().text());return -1;}return rows.size();
}
QVariantList AssistantRepository::activity(int limit) const
{
    QVariantList result;QSqlQuery query(database());query.prepare(QStringLiteral("SELECT id,kind,conversation_id,entity_id,safe_metadata_json,created_at FROM assistant_activity WHERE conversation_id IN (SELECT id FROM active_chats) ORDER BY created_at DESC,id DESC LIMIT ?"));query.addBindValue(qBound(1,limit,200));if(!query.exec())return result;while(query.next())result<<QVariantMap{{"id",query.value(0)},{"kind",query.value(1)},{"conversationId",query.value(2)},{"entityId",query.value(3)},{"metadataJson",query.value(4)},{"createdAt",query.value(5)}};return result;
}

QVariantList AssistantRepository::retrieveGrounding(const QString& prompt, int limit, QString* error, qint64 fileId) const
{
    if (error) error->clear();
    const QString clean = prompt.trimmed();
    if (clean.isEmpty() || clean.size() > MaxPromptChars) { setError(error, QStringLiteral("The question is outside the assistant input limit.")); return {}; }
    QStringList terms; QSet<QString> seen;
    QRegularExpression words(QStringLiteral("[\\p{L}\\p{N}_]+"));
    auto matches = words.globalMatch(clean);
    while (matches.hasNext() && terms.size() < 12) {
        QString term = matches.next().captured().toLower();
        if (term.size() < 2 || seen.contains(term)) continue;
        term.replace('"', QStringLiteral("\"\"")); seen.insert(term); terms << QStringLiteral("\"%1\"").arg(term);
    }
    if (terms.isEmpty()) return {};

    QSqlQuery query(database());
    query.prepare(QStringLiteral(R"(
        SELECT p.id,p.file_id,p.ordinal,p.text,f.name,bm25(passage_fts) AS rank
        FROM passage_fts
        JOIN passages p ON p.id=CAST(passage_fts.passage_id AS INTEGER)
        JOIN scoped_files f ON f.id=p.file_id
        WHERE passage_fts MATCH ? AND f.removed_at IS NULL AND (? < 0 OR f.id = ?)
        ORDER BY rank ASC,p.id ASC LIMIT ?
    )"));
    query.addBindValue(terms.join(QStringLiteral(" OR ")));
    query.addBindValue(fileId);
    query.addBindValue(fileId);
    query.addBindValue(qBound(1, limit, MaxExcerpts));
    if (!query.exec()) { setError(error, QStringLiteral("Grounded retrieval failed: %1").arg(query.lastError().text())); return {}; }

    QVariantList result;
    while (query.next()) {
        const QString text = query.value(QStringLiteral("text")).toString().left(MaxExcerptChars);
        result << QVariantMap{{QStringLiteral("id"), QStringLiteral("excerpt-%1").arg(query.value(QStringLiteral("id")).toLongLong())},
                              {QStringLiteral("file_id"), query.value(QStringLiteral("file_id"))},
                              {QStringLiteral("passage_ordinal"), query.value(QStringLiteral("ordinal"))},
                              {QStringLiteral("title"), query.value(QStringLiteral("name")).toString().left(512)},
                              {QStringLiteral("text"), text},
                              {QStringLiteral("sha256"), excerptHash(text)}};
    }
    return result;
}

QVariantMap AssistantRepository::beginTurn(const QString& prompt, const QString& providerMode,
                                            const QString& requestedConversationId, QString* error) const
{
    if (error) error->clear(); const QString clean = prompt.trimmed();
    if (clean.isEmpty() || clean.size() > MaxPromptChars || (providerMode != QStringLiteral("local") && providerMode != QStringLiteral("cloud"))) {
        setError(error, QStringLiteral("The turn has invalid assistant input or provider mode.")); return {};
    }
    QSqlDatabase db = database(); if (!db.transaction()) { setError(error, db.lastError().text()); return {}; }
    const QString timestamp = nowUtc(); QString conversationId = requestedConversationId.trimmed(); int sequence = 0;
    if (conversationId.isEmpty()) {
        conversationId = newId(QStringLiteral("conversation")); QSqlQuery conversation(db);
        conversation.prepare(QStringLiteral("INSERT INTO assistant_conversations(id,title,provider_mode,status,created_at,updated_at,project_id) VALUES(?,?,?,'active',?,?,(SELECT project_id FROM workspace_state))"));
        conversation.addBindValue(conversationId); conversation.addBindValue(clean.left(120)); conversation.addBindValue(providerMode); conversation.addBindValue(timestamp); conversation.addBindValue(timestamp);
        if (!conversation.exec()) { db.rollback(); setError(error, conversation.lastError().text()); return {}; }
    } else {
        QSqlQuery existing(db); existing.prepare(QStringLiteral("SELECT COALESCE(MAX(m.sequence),-1)+1 FROM active_chats c LEFT JOIN assistant_messages m ON m.conversation_id=c.id WHERE c.id=? AND c.status='active' GROUP BY c.id")); existing.addBindValue(conversationId);
        if (!existing.exec() || !existing.next()) { db.rollback(); setError(error, QStringLiteral("The conversation is unavailable.")); return {}; }
        sequence = existing.value(0).toInt();
    }
    const QString userId = newId(QStringLiteral("message")), assistantId = newId(QStringLiteral("message"));
    QSqlQuery message(db); message.prepare(QStringLiteral("INSERT INTO assistant_messages(id,conversation_id,sequence,role,status,content,created_at,completed_at) VALUES(?,?,?,'user','completed',?,?,?)"));
    message.addBindValue(userId); message.addBindValue(conversationId); message.addBindValue(sequence); message.addBindValue(clean); message.addBindValue(timestamp); message.addBindValue(timestamp);
    if (!message.exec()) { db.rollback(); setError(error, message.lastError().text()); return {}; }
    message.prepare(QStringLiteral("INSERT INTO assistant_messages(id,conversation_id,sequence,role,status,content,created_at) VALUES(?,?,?,'assistant','pending','',?)"));
    message.addBindValue(assistantId); message.addBindValue(conversationId); message.addBindValue(sequence + 1); message.addBindValue(timestamp);
    if (!message.exec()) { db.rollback(); setError(error, message.lastError().text()); return {}; }
    QSqlQuery touch(db); touch.prepare(QStringLiteral("UPDATE assistant_conversations SET provider_mode=?,updated_at=? WHERE id=?")); touch.addBindValue(providerMode); touch.addBindValue(timestamp); touch.addBindValue(conversationId);
    if (!touch.exec() || !recordActivity(db,QStringLiteral("turn_started"),conversationId,assistantId,{{QStringLiteral("providerMode"),providerMode}},error) || !db.commit()) { db.rollback(); if(error&&error->isEmpty())setError(error, touch.lastError().text().isEmpty() ? db.lastError().text() : touch.lastError().text()); return {}; }
    return {{QStringLiteral("conversationId"),conversationId},{QStringLiteral("userMessageId"),userId},{QStringLiteral("assistantMessageId"),assistantId}};
}

bool AssistantRepository::completeTurn(const QString& assistantMessageId, const QString& answer,
                                       const QString& provider, const QString& model,
                                       const QVariantList& citedExcerptIds, const QVariantList& suppliedContexts,
                                       QString* error, const QVariantMap& details) const
{
    if (error) error->clear();
    if (assistantMessageId.isEmpty() || answer.isEmpty() || answer.size() > MaxAnswerChars || provider.isEmpty() || model.isEmpty()) { setError(error, QStringLiteral("The terminal assistant result is invalid.")); return false; }
    const QString intent = details.value("intent").toString();
    if (!intent.isEmpty() && ((intent != "chat" && intent != "library") ||
        ((intent == "library") != !citedExcerptIds.isEmpty()) ||
        ((intent == "library") != !suppliedContexts.isEmpty()))) {
        setError(error, QStringLiteral("The answer did not meet the evidence requirements."));
        return false;
    }
    QHash<QString,QVariantMap> contexts;
    for (const QVariant& raw : suppliedContexts) { const QVariantMap item=raw.toMap(); const QString id=item.value(QStringLiteral("id")).toString(); if (id.isEmpty() || contexts.contains(id)) { setError(error, QStringLiteral("Supplied grounding is invalid.")); return false; } contexts.insert(id,item); }
    QSet<QString> cited;
    for (const QVariant& raw : citedExcerptIds) { const QString id=raw.toString(); if (!contexts.contains(id) || cited.contains(id)) { setError(error, QStringLiteral("The answer contains an invalid citation.")); return false; } cited.insert(id); }
    QSqlDatabase db=database(); if(!db.transaction()){setError(error,db.lastError().text());return false;}
    QSqlQuery state(db); state.prepare(QStringLiteral("SELECT conversation_id FROM assistant_messages WHERE id=? AND role='assistant' AND status IN ('pending','streaming')")); state.addBindValue(assistantMessageId);
    if(!state.exec()||!state.next()){db.rollback();setError(error,QStringLiteral("The pending assistant turn is unavailable."));return false;} const QString conversationId=state.value(0).toString();
    int ordinal=0;
    for(const QVariant& raw:citedExcerptIds){const QString id=raw.toString();const QVariantMap supplied=contexts.value(id);QSqlQuery passage(db);passage.prepare(QStringLiteral("SELECT p.text,p.anchor_type,p.page_number,p.char_start,p.char_end,p.time_start_ms,p.locator,f.name FROM passages p JOIN scoped_files f ON f.id=p.file_id WHERE p.file_id=? AND p.ordinal=? AND f.removed_at IS NULL"));passage.addBindValue(supplied.value(QStringLiteral("file_id")));passage.addBindValue(supplied.value(QStringLiteral("passage_ordinal")));
        if(!passage.exec()||!passage.next()){db.rollback();setError(error,QStringLiteral("A cited passage is no longer available."));return false;}const auto bounded=supplied.value("text").toString();
        if(bounded.isEmpty() || bounded.size()>MaxExcerptChars || !passage.value(0).toString().startsWith(bounded)
           || excerptHash(bounded)!=supplied.value(QStringLiteral("sha256")).toString()){db.rollback();setError(error,QStringLiteral("A cited passage changed before the answer completed."));return false;}
        QJsonObject locator{{QStringLiteral("excerptLength"),int(bounded.size())},{QStringLiteral("anchorType"),passage.value(1).toString()},{QStringLiteral("pageNumber"),passage.value(2).toInt()},{QStringLiteral("charStart"),passage.value(3).toInt()},{QStringLiteral("charEnd"),passage.value(4).toInt()},{QStringLiteral("timeStartMs"),passage.value(5).toInt()},{QStringLiteral("locator"),passage.value(6).toString()}};
        QSqlQuery insert(db);insert.prepare(QStringLiteral("INSERT INTO assistant_citations(message_id,ordinal,file_id,passage_ordinal,title,locator_json,excerpt_sha256) VALUES(?,?,?,?,?,?,?)"));insert.addBindValue(assistantMessageId);insert.addBindValue(ordinal++);insert.addBindValue(supplied.value(QStringLiteral("file_id")));insert.addBindValue(supplied.value(QStringLiteral("passage_ordinal")));insert.addBindValue(passage.value(7).toString().left(512));insert.addBindValue(QString::fromUtf8(QJsonDocument(locator).toJson(QJsonDocument::Compact)));insert.addBindValue(supplied.value(QStringLiteral("sha256")));
        if(!insert.exec()){db.rollback();setError(error,insert.lastError().text());return false;}}
    const QString timestamp=nowUtc();QSqlQuery update(db);update.prepare(QStringLiteral("UPDATE assistant_messages SET status='completed',content=?,provider=?,model=?,completed_at=? WHERE id=?"));update.addBindValue(answer);update.addBindValue(provider.left(64));update.addBindValue(model.left(256));update.addBindValue(timestamp);update.addBindValue(assistantMessageId);
    if(!update.exec()||update.numRowsAffected()!=1){db.rollback();setError(error,update.lastError().text());return false;}QSqlQuery touch(db);touch.prepare(QStringLiteral("UPDATE assistant_conversations SET updated_at=? WHERE id=?"));touch.addBindValue(timestamp);touch.addBindValue(conversationId);
    if (!intent.isEmpty()) {
        QSqlQuery metadata(db);
        metadata.prepare(QStringLiteral("INSERT INTO assistant_turn_details VALUES(?,?,?,?,?,?)"));
        metadata.addBindValue(assistantMessageId);
        metadata.addBindValue(intent);
        metadata.addBindValue(details.value("configuredMode").toString());
        metadata.addBindValue(details.value("route").toString());
        metadata.addBindValue(details.value("reason", QStringLiteral("configured")).toString());
        metadata.addBindValue(details.value("externalAttempt", false).toBool());
        if (!metadata.exec()) { db.rollback(); setError(error, metadata.lastError().text()); return false; }
    }
    if (details.contains("context")) {
        QSqlQuery trace(db);
        trace.prepare("INSERT INTO turn_context VALUES(?,?)");
        trace.addBindValue(assistantMessageId);
        trace.addBindValue(QString::fromUtf8(QJsonDocument::fromVariant(details.value("context")).toJson(QJsonDocument::Compact)));
        if (!trace.exec()) { db.rollback(); setError(error,trace.lastError().text()); return false; }
    }
    if(!touch.exec()||!recordActivity(db,QStringLiteral("turn_completed"),conversationId,assistantMessageId,{{QStringLiteral("provider"),provider.left(64)},{QStringLiteral("citationCount"),citedExcerptIds.size()},{QStringLiteral("intent"),intent},{QStringLiteral("reason"),details.value("reason")},{QStringLiteral("externalAttempt"),details.value("externalAttempt")}},error)||!db.commit()){db.rollback();if(error&&error->isEmpty())setError(error,touch.lastError().text().isEmpty()?db.lastError().text():touch.lastError().text());return false;}return true;
}

bool AssistantRepository::terminateTurn(const QString& assistantMessageId, const QString& status,
                                        const QString& partialContent, const QString& errorCode, QString* error) const
{
    if(error)error->clear();if(status!=QStringLiteral("interrupted")&&status!=QStringLiteral("failed")){setError(error,QStringLiteral("Invalid terminal status."));return false;}
    QSqlDatabase db=database();if(!db.transaction()){setError(error,db.lastError().text());return false;}QSqlQuery lookup(db);lookup.prepare(QStringLiteral("SELECT conversation_id FROM assistant_messages WHERE id=? AND role='assistant' AND status IN ('pending','streaming')"));lookup.addBindValue(assistantMessageId);if(!lookup.exec()||!lookup.next()){db.rollback();setError(error,QStringLiteral("The pending assistant turn is unavailable."));return false;}const QString conversationId=lookup.value(0).toString();QSqlQuery query(db);query.prepare(QStringLiteral("UPDATE assistant_messages SET status=?,content=?,error_code=?,completed_at=? WHERE id=? AND role='assistant' AND status IN ('pending','streaming')"));query.addBindValue(status);query.addBindValue(partialContent.isNull() ? QStringLiteral("") : partialContent.left(MaxAnswerChars));query.addBindValue(errorCode.left(64));query.addBindValue(nowUtc());query.addBindValue(assistantMessageId);
    if(!query.exec()||query.numRowsAffected()!=1||!recordActivity(db,status==QStringLiteral("interrupted")?QStringLiteral("turn_interrupted"):QStringLiteral("turn_failed"),conversationId,assistantMessageId,{{QStringLiteral("errorCode"),errorCode.left(64)}},error)||!db.commit()){db.rollback();if(error&&error->isEmpty())setError(error,query.lastError().text());return false;}return true;
}

bool AssistantRepository::suggestMemory(const QString& messageId,const QString& text,const QString& category,const QString& rationale,QString* error) const
{
    if(error)error->clear();const QString clean=text.trimmed(),kind=category.trimmed();static const QRegularExpression categoryPattern(QStringLiteral("^[A-Za-z0-9_-]{1,64}$"));
    if(clean.isEmpty()||clean.size()>1024||!categoryPattern.match(kind).hasMatch()||rationale.size()>1024){setError(error,QStringLiteral("The memory suggestion is outside its bounded format."));return false;}
    QSqlQuery source(database());source.prepare(QStringLiteral("SELECT 1 FROM assistant_messages WHERE conversation_id IN (SELECT id FROM active_chats) AND id=? AND role='assistant' AND status='completed'"));source.addBindValue(messageId);if(!source.exec()||!source.next()){setError(error,QStringLiteral("Only a completed assistant answer can provide suggestion provenance."));return false;}
    QSqlQuery insert(database());insert.prepare(QStringLiteral("INSERT INTO memory_suggestions(id,message_id,proposed_text,category,rationale,status,created_at) VALUES(?,?,?,?,?,'pending',?)"));insert.addBindValue(newId(QStringLiteral("suggestion")));insert.addBindValue(messageId);insert.addBindValue(clean);insert.addBindValue(kind);insert.addBindValue(rationale.trimmed());insert.addBindValue(nowUtc());if(!insert.exec()){setError(error,insert.lastError().text());return false;}return true;
}
bool AssistantRepository::reviewMemorySuggestion(const QString& suggestionId,bool approve,QString* error) const
{
    if(error)error->clear();QSqlDatabase db=database();if(!db.transaction()){setError(error,db.lastError().text());return false;}QSqlQuery suggestion(db);suggestion.prepare(QStringLiteral("SELECT message_id,proposed_text,category FROM memory_suggestions WHERE id=? AND status='pending' AND message_id IN (SELECT id FROM assistant_messages WHERE conversation_id IN (SELECT id FROM active_chats))"));suggestion.addBindValue(suggestionId);if(!suggestion.exec()||!suggestion.next()){db.rollback();setError(error,QStringLiteral("The pending memory suggestion is unavailable."));return false;}const QString timestamp=nowUtc();
    QSqlQuery update(db);update.prepare(QStringLiteral("UPDATE memory_suggestions SET status=?,reviewed_at=? WHERE id=? AND status='pending'"));update.addBindValue(approve?QStringLiteral("approved"):QStringLiteral("rejected"));update.addBindValue(timestamp);update.addBindValue(suggestionId);if(!update.exec()||update.numRowsAffected()!=1){db.rollback();setError(error,update.lastError().text());return false;}
    if (approve) {
        const auto issue = memoryIssue(suggestion.value(1).toString(), suggestion.value(2).toString());
        if (!issue.isEmpty()) { db.rollback(); setError(error, issue); return false; }
        QJsonObject provenance{{QStringLiteral("messageId"),suggestion.value(0).toString()},{QStringLiteral("suggestionId"),suggestionId}};QSqlQuery memory(db);memory.prepare(QStringLiteral("INSERT INTO assistant_memories(id,suggestion_id,memory_text,category,provenance_json,created_at,updated_at,project_id) VALUES(?,?,?,?,?,?,?,(SELECT project_id FROM workspace_state))"));memory.addBindValue(newId(QStringLiteral("memory")));memory.addBindValue(suggestionId);memory.addBindValue(suggestion.value(1));memory.addBindValue(suggestion.value(2));memory.addBindValue(QString::fromUtf8(QJsonDocument(provenance).toJson(QJsonDocument::Compact)));memory.addBindValue(timestamp);memory.addBindValue(timestamp);if(!memory.exec()){db.rollback();setError(error,memory.lastError().text());return false;}}
    if(!db.commit()){db.rollback();setError(error,db.lastError().text());return false;}return true;
}
bool AssistantRepository::createPersonalMemory(const QString &project,const QString &text,
                                               const QString &category,QString *error) const
{
    if (error) error->clear();
    const auto value=text.trimmed();
    static const QRegularExpression kind("^[a-z][a-z_]{0,63}$");
    if (value.isEmpty() || value.size()>1024 || value.contains(QChar::Null) || !kind.match(category).hasMatch()) {
        setError(error,"Choose a category and enter up to 1,024 characters.");
        return false;
    }
    const auto issue=memoryIssue(value,category);
    if (!issue.isEmpty()) { setError(error,issue); return false; }
    QSqlQuery insert(database());
    insert.prepare(R"(INSERT INTO assistant_memories(id,memory_text,category,provenance_json,created_at,updated_at,project_id)
        SELECT ?,?,?,'{"source":"user"}',?,?,project_id FROM workspace_state WHERE project_id=?)");
    const auto timestamp=nowUtc();
    for (const auto &field : {newId("memory"),value,category,timestamp,timestamp,project})
        insert.addBindValue(field);
    if (insert.exec() && insert.numRowsAffected()==1) return true;
    setError(error,"Check the active project and try saving the memory again.");
    return false;
}

bool AssistantRepository::updateMemory(const QString& memoryId,const QString& text,const QString& category,QString* error) const
{
    if(error)error->clear();const QString clean=text.trimmed(),kind=category.trimmed();static const QRegularExpression categoryPattern(QStringLiteral("^[A-Za-z0-9_-]{1,64}$"));if(clean.isEmpty()||clean.size()>1024||!categoryPattern.match(kind).hasMatch()){setError(error,QStringLiteral("The memory is outside its bounded format."));return false;}const auto issue=memoryIssue(clean,kind,memoryId);
    if (!issue.isEmpty()) {setError(error,issue); return false;}
    QSqlQuery query(database());query.prepare(QStringLiteral("UPDATE assistant_memories SET memory_text=?,category=?,updated_at=? WHERE id=? AND deleted_at IS NULL AND project_id=(SELECT project_id FROM workspace_state)"));query.addBindValue(clean);query.addBindValue(kind);query.addBindValue(nowUtc());query.addBindValue(memoryId);if(!query.exec()||query.numRowsAffected()!=1){setError(error,query.lastError().text().isEmpty()?QStringLiteral("The active memory is unavailable."):query.lastError().text());return false;}return true;
}
bool AssistantRepository::deleteMemory(const QString& memoryId,QString* error) const
{
    if(error)error->clear();QSqlQuery query(database());query.prepare(QStringLiteral("UPDATE assistant_memories SET deleted_at=?,updated_at=? WHERE id=? AND deleted_at IS NULL AND project_id=(SELECT project_id FROM workspace_state)"));const QString timestamp=nowUtc();query.addBindValue(timestamp);query.addBindValue(timestamp);query.addBindValue(memoryId);if(!query.exec()||query.numRowsAffected()!=1){setError(error,query.lastError().text().isEmpty()?QStringLiteral("The active memory is unavailable."):query.lastError().text());return false;}return true;
}
QVariantList AssistantRepository::memorySuggestions() const
{
    QVariantList result;QSqlQuery query(database());if(!query.exec(QStringLiteral("SELECT id,message_id,proposed_text,category,rationale,status,created_at,reviewed_at FROM memory_suggestions WHERE message_id IN (SELECT id FROM assistant_messages WHERE conversation_id IN (SELECT id FROM active_chats)) ORDER BY created_at DESC,id DESC")))return result;while(query.next())result<<QVariantMap{{"id",query.value(0)},{"messageId",query.value(1)},{"text",query.value(2)},{"category",query.value(3)},{"rationale",query.value(4)},{"status",query.value(5)},{"createdAt",query.value(6)},{"reviewedAt",query.value(7)}};return result;
}
QVariantList AssistantRepository::memories() const
{
    QVariantList result;QSqlQuery query(database());if(!query.exec(QStringLiteral("SELECT id,memory_text,category,provenance_json,created_at,updated_at,expires FROM available_memories ORDER BY updated_at DESC,id DESC")))return result;while(query.next())result<<QVariantMap{{"id",query.value(0)},{"text",query.value(1)},{"category",query.value(2)},{"provenanceJson",query.value(3)},{"expires",query.value(6)},{"createdAt",query.value(4)},{"updatedAt",query.value(5)}};return result;
}
QVariantList AssistantRepository::approvedMemories(int limit) const
{
    QVariantList result;QSqlQuery query(database());query.prepare(QStringLiteral("SELECT id,category,memory_text FROM available_memories ORDER BY updated_at DESC,id DESC LIMIT ?"));query.addBindValue(qBound(1,limit,10));if(!query.exec())return result;while(query.next())result<<QVariantMap{{"id",query.value(0)},{"category",query.value(1)},{"text",query.value(2)}};return result;
}
bool AssistantRepository::createExecutionDraft(const QString& messageId,const QString& objective,const QString& rationale,QString* error) const
{
    if(error)error->clear();const QString clean=objective.trimmed();if(clean.isEmpty()||clean.size()>4096||rationale.size()>2048){setError(error,QStringLiteral("The execution draft is outside its bounded format."));return false;}QSqlDatabase db=database();if(!db.transaction()){setError(error,db.lastError().text());return false;}QSqlQuery source(db);source.prepare(QStringLiteral("SELECT conversation_id FROM assistant_messages WHERE conversation_id IN (SELECT id FROM active_chats) AND id=? AND role='assistant' AND status='completed' AND EXISTS (SELECT 1 FROM assistant_citations WHERE message_id=assistant_messages.id)"));source.addBindValue(messageId);if(!source.exec()||!source.next()){db.rollback();setError(error,QStringLiteral("A completed assistant answer is required as draft provenance."));return false;}const QString conversationId=source.value(0).toString(),timestamp=nowUtc(),draftId=newId(QStringLiteral("draft"));QSqlQuery insert(db);insert.prepare(QStringLiteral("INSERT INTO execution_drafts(id,conversation_id,message_id,objective,rationale,status,created_at,updated_at) VALUES(?,?,?,?,?,'draft',?,?)"));insert.addBindValue(draftId);insert.addBindValue(conversationId);insert.addBindValue(messageId);insert.addBindValue(clean);insert.addBindValue(rationale.trimmed());insert.addBindValue(timestamp);insert.addBindValue(timestamp);if(!insert.exec()||!recordActivity(db,QStringLiteral("draft_created"),conversationId,draftId,{},error)||!db.commit()){db.rollback();if(error&&error->isEmpty())setError(error,insert.lastError().text());return false;}return true;
}
QVariantList AssistantRepository::executionDrafts(const QString& conversationId) const
{
    QVariantList result;QSqlQuery query(database());query.prepare(QStringLiteral("SELECT id,message_id,project_id,objective,rationale,status,created_at,updated_at FROM execution_drafts WHERE conversation_id IN (SELECT id FROM active_chats) AND conversation_id=? ORDER BY created_at DESC,id DESC"));query.addBindValue(conversationId);if(!query.exec())return result;while(query.next())result<<QVariantMap{{"id",query.value(0)},{"messageId",query.value(1)},{"projectId",query.value(2)},{"objective",query.value(3)},{"rationale",query.value(4)},{"status",query.value(5)},{"createdAt",query.value(6)},{"updatedAt",query.value(7)}};return result;
}
QVariantMap AssistantRepository::handoffExecutionDraft(const QString& draftId,QString* error) const
{
    if(error)error->clear();QSqlDatabase db=database();if(!db.transaction()){setError(error,db.lastError().text());return {};}QSqlQuery draft(db);draft.prepare(QStringLiteral("SELECT id,conversation_id,message_id,objective,rationale FROM execution_drafts WHERE id=? AND status='draft' AND conversation_id IN (SELECT id FROM active_chats)"));draft.addBindValue(draftId);if(!draft.exec()||!draft.next()){db.rollback();setError(error,QStringLiteral("The execution draft is unavailable or was already handed off."));return {};}const QString conversationId=draft.value(1).toString();QVariantMap result{{"id",draft.value(0)},{"conversationId",draft.value(1)},{"messageId",draft.value(2)},{"objective",draft.value(3)},{"rationale",draft.value(4)}};QSqlQuery update(db);update.prepare(QStringLiteral("UPDATE execution_drafts SET status='handed_off',updated_at=? WHERE id=? AND status='draft' AND conversation_id IN (SELECT id FROM active_chats)"));update.addBindValue(nowUtc());update.addBindValue(draftId);if(!update.exec()||update.numRowsAffected()!=1||!recordActivity(db,QStringLiteral("draft_handed_off"),conversationId,draftId,{},error)||!db.commit()){db.rollback();if(error&&error->isEmpty())setError(error,update.lastError().text());return {};}return result;
}

QVariantList AssistantRepository::messages(const QString& conversationId) const
{
    QVariantList result;QSqlQuery query(database());query.prepare(QStringLiteral("SELECT m.id,m.sequence,m.role,m.status,m.content,m.provider,m.model,m.error_code,m.created_at,m.completed_at,d.intent,d.route,d.reason,d.external_attempt,tc.details FROM assistant_messages m LEFT JOIN turn_context tc ON tc.message_id=m.id LEFT JOIN assistant_turn_details d ON m.id=d.message_id WHERE m.conversation_id=? AND m.conversation_id IN (SELECT id FROM active_chats) ORDER BY m.sequence"));query.addBindValue(conversationId);if(!query.exec())return result;while(query.next()){QVariantMap item{{"id",query.value(0)},{"sequence",query.value(1)},{"role",query.value(2)},{"status",query.value(3)},{"content",query.value(4)},{"provider",query.value(5)},{"model",query.value(6)},{"errorCode",query.value(7)},{"createdAt",query.value(8)},{"completedAt",query.value(9)},{"intent",query.value(10)},{"route",query.value(11)},{"routeReason",query.value(12)},{"externalAttempt",query.value(13)},{"context",QJsonDocument::fromJson(query.value(14).toByteArray()).toVariant()}};QSqlQuery citations(database());citations.prepare(QStringLiteral("SELECT ordinal,file_id,passage_ordinal,title,locator_json,excerpt_sha256 FROM assistant_citations WHERE message_id=? ORDER BY ordinal"));citations.addBindValue(query.value(0));QVariantList values;if(citations.exec())while(citations.next())values<<QVariantMap{{"ordinal",citations.value(0)},{"fileId",citations.value(1)},{"passageOrdinal",citations.value(2)},{"title",citations.value(3)},{"locatorJson",citations.value(4)},{"excerptSha256",citations.value(5)}};item["citations"]=values;result<<item;}return result;
}

QVariantList AssistantRepository::recentHistory(const QString& conversationId) const
{
    QVariantList result;
    if (conversationId.isEmpty()) return result;
    QSqlQuery query(database());
    query.prepare(QStringLiteral(R"(
        SELECT u.content, a.content, t.details, a.created_at
        FROM assistant_messages a
        JOIN assistant_messages u ON u.conversation_id=a.conversation_id AND u.sequence=a.sequence-1
        LEFT JOIN turn_context t ON t.message_id=a.id
        WHERE a.conversation_id=? AND a.conversation_id IN (SELECT id FROM active_chats) AND a.role='assistant' AND u.role='user'
          AND a.status='completed' AND u.status='completed' AND a.model<>'ELLA memory'
        ORDER BY a.sequence DESC LIMIT 6
    )"));
    query.addBindValue(conversationId);
    if (!query.exec()) return result;
    qsizetype size = 0;
    while (query.next()) {
        const QString user = query.value(0).toString().left(3500), answer = contextAnswer(query,database()).left(4000);
        if (size + user.size() + answer.size() > 12000) break;
        if (user.isEmpty() || answer.isEmpty()) continue;
        result.prepend(QVariantMap{{"role","assistant"},{"text",answer}});
        result.prepend(QVariantMap{{"role","user"},{"text",user}});
        size += user.size() + answer.size();
    }
    return result;
}

QVariantList AssistantRepository::conversations(const QString &search, bool archived) const
{
    QSqlQuery q(database());
    q.prepare(R"(SELECT id,title,provider_mode,status,created_at,updated_at FROM active_chats c
        WHERE status=? AND (?='' OR instr(lower(title),lower(?))>0 OR EXISTS
        (SELECT 1 FROM assistant_messages m WHERE m.conversation_id=c.id AND instr(lower(content),lower(?))>0))
        ORDER BY updated_at DESC,id DESC)");
    q.addBindValue(archived ? "archived":"active");
    const auto term = search.trimmed().left(256);
    for (int i=0;i<3;++i) q.addBindValue(term.isEmpty()?QStringLiteral(""):term);
    QVariantList out;
    if (q.exec()) while(q.next())
        out << QVariantMap{{"id",q.value(0)},{"title",q.value(1)},{"providerMode",q.value(2)},
            {"status",q.value(3)},{"createdAt",q.value(4)},{"updatedAt",q.value(5)}};
    return out;
}

bool AssistantRepository::changeConversation(const QString &id, const QString &title, bool archived) const
{
    if (title.trimmed().isEmpty() || title.size()>120) return false;
    QSqlQuery q(database());
    q.prepare("UPDATE assistant_conversations SET title=?,status=?,updated_at=? WHERE id=? AND id IN (SELECT id FROM active_chats)");
    q.addBindValue(title.trimmed());
    q.addBindValue(archived?"archived":"active");
    q.addBindValue(nowUtc());
    q.addBindValue(id);
    return q.exec() && q.numRowsAffected()==1;
}

QString AssistantRepository::lastChat() const
{
    QSqlQuery q(database());
    if (!q.exec("SELECT c.id FROM active_chats c JOIN last_chat l ON l.conversation_id=c.id WHERE status='active'") || !q.next()) return {};
    return q.value(0).toString();
}

bool AssistantRepository::rememberChat(const QString &id) const
{
    QSqlQuery q(database());
    if (id.isEmpty()) return q.exec("DELETE FROM last_chat WHERE project_id=(SELECT project_id FROM workspace_state)");
    q.prepare("INSERT OR REPLACE INTO last_chat SELECT project_id,id FROM active_chats WHERE id=? AND status='active'");
    q.addBindValue(id);
    return q.exec() && q.numRowsAffected()==1;
}

bool AssistantRepository::savePartial(const QString &id, const QString &partial) const
{
    if (partial.isEmpty() || partial.size()>MaxAnswerChars) return false;
    QSqlQuery q(database());
    q.prepare("UPDATE assistant_messages SET content=?,status='streaming' WHERE id=? AND role='assistant' AND status IN ('pending','streaming')");
    q.addBindValue(partial);
    q.addBindValue(id);
    return q.exec() && q.numRowsAffected()==1;
}

QString AssistantRepository::digest(const QString &id, bool olderOnly) const
{
    QSqlQuery q(database());
    q.prepare(R"(SELECT u.content,a.content,t.details,a.created_at FROM assistant_messages a JOIN assistant_messages u
        ON u.conversation_id=a.conversation_id AND u.sequence=a.sequence-1
        LEFT JOIN turn_context t ON t.message_id=a.id
        WHERE a.conversation_id=? AND a.conversation_id IN (SELECT id FROM active_chats)
        AND a.status='completed' AND a.role='assistant' AND a.model<>'ELLA memory'
        ORDER BY a.sequence DESC LIMIT 12 OFFSET ?)");
    q.addBindValue(id);
    q.addBindValue(olderOnly?6:0);
    QStringList lines;
    if (q.exec()) while (q.next()) {
        const auto answer=contextAnswer(q,database()).simplified().section(". ",0,0);
        lines.prepend(QString("• %1 → %2").arg(q.value(0).toString().simplified().left(80),answer.left(120)));
    }
    return lines.join('\n').right(olderOnly?1000:2600);
}

QString AssistantRepository::memoryIssue(const QString &text, const QString &category,const QString &exceptId) const
{
    static const QRegularExpression key(R"(^(.{2,80}?)(?:\s*[:=]\s*|\s+(?:is|are|was|should be)\s+)(.+)$)");
    const auto value=text.simplified().toCaseFolded();
    const auto pair=key.match(value);
    for (const auto &raw : memories()) {
        const auto item=raw.toMap();
        if (item.value("id")==exceptId) continue;
        const auto other=item.value("text").toString().simplified().toCaseFolded();
        if (value==other) return "That memory is already saved.";
        if (category!=item.value("category").toString()) continue;
        auto existing=key.match(other);
        if ((pair.hasMatch() && existing.hasMatch() && pair.captured(1)==existing.captured(1)) ||
            (value.startsWith("i prefer ") && other.startsWith("i prefer ") &&
             value.section(' ',-1)==other.section(' ',-1)))
            return "Possible conflicting memory. Review and edit or delete the previous value first.";
    }
    return {};
}

bool AssistantRepository::setExpiry(const QString &id,const QString &date) const
{
    if (!date.isEmpty() && (date.size()!=10 || !QDate::fromString(date,Qt::ISODate).isValid())) return false;
    QSqlQuery q(database());
    q.prepare("UPDATE assistant_memories SET expires=?,updated_at=? WHERE id=? AND id IN (SELECT id FROM available_memories)");
    q.addBindValue(date.isEmpty()?QStringLiteral(""):date);
    q.addBindValue(nowUtc());
    q.addBindValue(id);
    return q.exec() && q.numRowsAffected()==1;
}

QVariantList AssistantRepository::citedPassages(const QString &conversation, QString *error) const
{
    if (error) error->clear();
    QSqlQuery q(database());
    // Keep missing rows so that a removed or unlinked source invalidates the whole reference.
    q.prepare(R"(SELECT c.file_id,c.passage_ordinal,c.excerpt_sha256,c.locator_json,p.id,p.text,f.name
        FROM assistant_citations c
        LEFT JOIN scoped_files f ON f.id=c.file_id
        LEFT JOIN passages p ON p.file_id=f.id AND p.ordinal=c.passage_ordinal
        WHERE c.message_id=(
            SELECT m.id FROM assistant_messages m JOIN active_chats a ON m.conversation_id=a.id
            WHERE a.id=? AND a.status='active' AND m.status='completed'
            AND EXISTS(SELECT 1 FROM assistant_citations x WHERE x.message_id=m.id)
            ORDER BY m.sequence DESC LIMIT 1)
        ORDER BY c.ordinal LIMIT ?)");
    q.addBindValue(conversation);
    q.addBindValue(MaxExcerpts);
    if (!q.exec()) { setError(error,"Could not load the previous citations."); return {}; }
    QVariantList result;
    while (q.next()) {
        const auto locator=QJsonDocument::fromJson(q.value(3).toByteArray()).object();
        const int length=locator.value("excerptLength").toInt(MaxExcerptChars);
        const auto text=q.value(5).toString().left(qBound(0,length,MaxExcerptChars));
        if (text.isEmpty() || excerptHash(text)!=q.value(2).toString()) {
            setError(error,"The cited text changed or is unavailable in this project. Select the source again.");
            return {};
        }
        result << QVariantMap{{"id",QString("excerpt-%1").arg(q.value(4).toLongLong())},
            {"file_id",q.value(0)},{"passage_ordinal",q.value(1)},{"title",q.value(6).toString().left(512)},
            {"text",text},{"sha256",q.value(2)}};
    }
    if (result.isEmpty()) setError(error,"Which source should I check? Ask a Library question or attach a document first.");
    return result;
}

QVariantList AssistantRepository::selectedPassages(const QVariantList &files,const QString &question,QString *error) const
{
    QVariantList out;
    if (files.isEmpty() || files.size()>3) { setError(error,"Choose one to three indexed documents."); return {}; }
    QSet<qint64> seen;
    for (const auto &file : files) {
        const auto id=file.toLongLong();
        if (id<=0 || seen.contains(id)) { setError(error,"Choose distinct sources."); return {}; }
        seen.insert(id);
        const int count=files.size()==1 ? 3 : (files.size()==2?2:1);
        auto contexts=retrieveGrounding(question,count,error,id);
        if (error && !error->isEmpty()) return {};
        if (contexts.isEmpty()) {
            QSqlQuery q(database());
            q.prepare(R"(SELECT p.id,p.ordinal,p.text,f.name FROM passages p JOIN scoped_files f ON f.id=p.file_id
                WHERE f.id=? AND length(trim(p.text))>0 ORDER BY p.ordinal LIMIT ?)");
            q.addBindValue(id);
            q.addBindValue(count);
            if (!q.exec()) {setError(error,"Cannot load selected passages.");return {};}
            while (q.next()) {
                const auto text=q.value(2).toString().left(MaxExcerptChars);
                contexts << QVariantMap{{"id",QString("excerpt-%1").arg(q.value(0).toLongLong())},
                    {"file_id",id},{"passage_ordinal",q.value(1)},{"title",q.value(3).toString().left(512)},
                    {"text",text},{"sha256",excerptHash(text)}};
            }
        }
        if (contexts.isEmpty()) {setError(error,"Check that each document is indexed and linked to this project.");return {};}
        out.append(contexts);
    }
    return out;
}

QVariantList AssistantRepository::personalContext(const QString &conversation, const QString &prompt) const
{
    QVariantList result;
    auto add=[&](QString id, QString label, QString value) {
        if (!value.isEmpty()) result << QVariantMap{{"id",id},{"category",label},{"text",value.left(1024)}};
    };
    add("older-turns","conversation_summary",digest(conversation,true));
    QSqlQuery project(database());
    if (!project.exec("SELECT id,name,objective,description,deadline FROM projects WHERE id=(SELECT project_id FROM workspace_state)") || !project.next()) return result;
    const QString id=project.value(0).toString();
    if (id!="personal") {
        add("project-scope","project",QStringList{project.value(1).toString(),project.value(2).toString().left(480),
            project.value(3).toString().left(380), project.value(4).toString()}.join(" · "));
    }
    if (id!="personal" || prompt.contains(QRegularExpression(R"(\b(tasks?|deadlines?|agenda|schedule|priorities)\b)",QRegularExpression::CaseInsensitiveOption))) {
        QSqlQuery q(database());
        q.prepare("SELECT title,deadline FROM personal_tasks WHERE project_id=? AND removed=0 AND status!='done' ORDER BY deadline='',deadline,priority LIMIT 5");
        q.addBindValue(id);
        QStringList tasks;
        if (q.exec()) while(q.next()) tasks << q.value(0).toString().left(160)+" "+q.value(1).toString();
        add("open-tasks","tasks",tasks.join('\n'));
    }
    // Only consult other conversations when the user asks for a prior discussion.
    if (prompt.contains(QRegularExpression(R"(\b(previous|earlier|last|prior) (chat|conversation|discussion)\b)",QRegularExpression::CaseInsensitiveOption))) {
        QSqlQuery q(database());
        q.prepare("SELECT id FROM active_chats WHERE status='active' AND id<>? ORDER BY updated_at DESC LIMIT 1");
        q.addBindValue(conversation.isEmpty()?QStringLiteral(""):conversation);
        if (q.exec() && q.next()) add(q.value(0).toString(),"recent_chat",digest(q.value(0).toString()).right(1024));
    }
    return result;
}
