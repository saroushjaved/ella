#include "AssistantService.h"

#include <QCoreApplication>
#include <QDir>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRegularExpression>

namespace { constexpr int MaxFrame=65536,TimeoutMs=1800,MaxPrompt=8192,MaxAnswer=16384; }

AssistantService::AssistantService(QObject* parent):QObject(parent) {
    m_process.setProcessChannelMode(QProcess::SeparateChannels);
    connect(&m_process,&QProcess::readyReadStandardOutput,this,&AssistantService::readOutput);
    connect(&m_process,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),this,&AssistantService::processFinished);
    m_timeout.setSingleShot(true);connect(&m_timeout,&QTimer::timeout,this,&AssistantService::timedOut);
    ensureStarted();
}
AssistantService::~AssistantService(){
    if(m_process.state()==QProcess::NotRunning)return;
    send({{"protocol_version",1},{"request_id",nextId("shutdown")},{"type","shutdown"}});m_process.closeWriteChannel();
    if(!m_process.waitForFinished(500)){m_process.terminate();if(!m_process.waitForFinished(500))m_process.kill();m_process.waitForFinished(500);}
}
QString AssistantService::nextId(const QString& prefix){return prefix+"-"+QString::number(++m_counter);}
void AssistantService::ensureStarted(){
    if(m_process.state()!=QProcess::NotRunning)return;
    const QString root=QDir(QCoreApplication::applicationDirPath()).absoluteFilePath("..");
    const QString python=qEnvironmentVariable("ELLA_ASSISTANT_PYTHON",qEnvironmentVariable("ELLA_FAKE_ENGINE_PYTHON",QDir(root).filePath("engine/.venv/Scripts/python.exe")));
    m_process.setWorkingDirectory(root);m_process.start(python,{"-I","-m","localforge.integration.fake_assistant"});
    if(!m_process.waitForStarted(1500)){m_connection="unavailable";m_status="Assistant simulation could not start.";emit connectionStateChanged();emit requestStateChanged();return;}
    send({{"protocol_version",1},{"request_id",nextId("hello")},{"type","hello"},{"client","ella-desktop"}});m_timeout.start(TimeoutMs);
}
void AssistantService::reconnect(){
    if(m_process.state()!=QProcess::NotRunning){m_process.kill();m_process.waitForFinished(500);}m_timeout.stop();m_buffer.clear();m_activeId.clear();m_contextIds.clear();m_connection="starting";m_state="idle";m_status="Restarting assistant simulation.";emit connectionStateChanged();emit requestStateChanged();ensureStarted();
}
void AssistantService::send(const QJsonObject& value){
    QByteArray data=QJsonDocument(value).toJson(QJsonDocument::Compact);if(data.size()+1>MaxFrame){fail("Assistant request exceeds the protocol limit.");return;}data.append('\n');m_process.write(data);
}
bool AssistantService::sendPrompt(const QString& prompt,const QVariantList& contexts,const QVariantList& memories,const QString& scenario){
    if(!available()||active())return false;const QString clean=prompt.trimmed();
    static const QSet<QString> scenarios={"success","failure","cancellation","timeout","malformed","disconnect"};
    static const QRegularExpression id("^[A-Za-z0-9-]{1,64}$"),sha("^[0-9a-f]{64}$");
    if(clean.isEmpty()||clean.size()>MaxPrompt||contexts.size()>12||memories.size()>10||!scenarios.contains(scenario)){m_status="Assistant input exceeds its bounded contract.";emit requestStateChanged();return false;}
    QJsonArray contextValues,memoryValues;m_contextIds.clear();
    for(const QVariant& raw:contexts){const QVariantMap item=raw.toMap();const QString excerptId=item.value("id").toString(),hash=item.value("sha256").toString();if(item.size()!=6||!item.contains("file_id")||!item.contains("passage_ordinal")||!item.contains("title")||!item.contains("text")||!id.match(excerptId).hasMatch()||item.value("file_id").toInt()<0||item.value("passage_ordinal").toInt()<0||item.value("title").toString().size()>512||item.value("text").toString().size()>4096||!sha.match(hash).hasMatch()){m_status="Assistant context is invalid.";emit requestStateChanged();return false;}m_contextIds.insert(excerptId);contextValues.append(QJsonObject::fromVariantMap(item));}
    for(const QVariant& raw:memories){const QVariantMap item=raw.toMap();if(item.size()!=3||!item.contains("category")||!item.contains("text")||!id.match(item.value("id").toString()).hasMatch()||item.value("category").toString().size()>64||item.value("text").toString().size()>1024){m_status="Assistant memory context is invalid.";emit requestStateChanged();return false;}memoryValues.append(QJsonObject::fromVariantMap(item));}
    m_activeId=nextId("chat");m_lastSequence=0;m_answer.clear();m_citations.clear();emit answerChanged();m_state="running";m_status="Generating a deterministic assistant answer.";emit requestStateChanged();
    send({{"protocol_version",1},{"request_id",m_activeId},{"type","chat"},{"prompt",clean},{"contexts",contextValues},{"memories",memoryValues},{"simulation_scenario",scenario}});m_timeout.start(TimeoutMs);return true;
}
void AssistantService::cancel(){if(!active()||m_activeId.isEmpty())return;m_state="cancelling";m_status="Cancelling assistant answer.";emit requestStateChanged();send({{"protocol_version",1},{"request_id",nextId("cancel")},{"type","cancel"},{"target_request_id",m_activeId}});m_timeout.start(TimeoutMs);}
void AssistantService::readOutput(){
    m_buffer+=m_process.readAllStandardOutput();if(m_buffer.size()>MaxFrame&&!m_buffer.contains('\n')){fail("Assistant sent an oversized message.");m_process.kill();return;}
    while(true){const int end=m_buffer.indexOf('\n');if(end<0)break;const QByteArray frame=m_buffer.left(end);m_buffer.remove(0,end+1);if(frame.size()+1>MaxFrame){fail("Assistant sent an oversized message.");continue;}QJsonParseError error;const QJsonDocument document=QJsonDocument::fromJson(frame,&error);if(error.error!=QJsonParseError::NoError||!document.isObject()){fail("Assistant sent a malformed message.");m_process.kill();return;}handle(document.object());}
}
void AssistantService::handle(const QJsonObject& value){
    if(value.value("protocol_version").toInt()!=1||!value.value("request_id").isString()||!value.value("type").isString()){fail("Assistant protocol mismatch.");return;}const QString type=value.value("type").toString(),requestId=value.value("request_id").toString();
    if(type=="hello"){m_timeout.stop();m_connection="available";m_status="Deterministic assistant simulation is ready.";emit connectionStateChanged();emit requestStateChanged();return;}
    if(type=="cancel_ack"||type=="shutdown_ack")return;
    if(requestId!=m_activeId||!active()){fail("Assistant response correlation failed.");return;}m_timeout.start(TimeoutMs);
    if(type=="accepted"){m_status="Assistant request accepted.";emit requestStateChanged();}
    else if(type=="chunk"){const int sequence=value.value("sequence").toInt();const QString text=value.value("text").toString();if(sequence!=m_lastSequence+1||m_answer.size()+text.size()>MaxAnswer){fail("Assistant stream ordering or size validation failed.");return;}m_lastSequence=sequence;m_answer+=text;emit answerChanged();}
    else if(type=="success"){m_timeout.stop();const QString answer=value.value("answer").toString();if(answer!=m_answer||answer.size()>MaxAnswer){fail("Assistant terminal answer did not match its stream.");return;}QVariantList citations;for(const QJsonValue& raw:value.value("citations").toArray()){const QString excerptId=raw.toObject().value("excerpt_id").toString();if(!m_contextIds.contains(excerptId)){fail("Assistant cited context it was not given.");return;}citations.append(QVariantMap{{"excerptId",excerptId}});}m_citations=citations;m_state="succeeded";m_status="Assistant simulation completed.";emit answerChanged();emit requestStateChanged();m_activeId.clear();m_contextIds.clear();}
    else if(type=="failure"){m_timeout.stop();m_state="failed";m_status=value.value("message").toString("Assistant request failed.");emit requestStateChanged();m_activeId.clear();m_contextIds.clear();}
    else if(type=="cancelled"){m_timeout.stop();m_state="cancelled";m_status="Assistant answer cancelled.";emit requestStateChanged();m_activeId.clear();m_contextIds.clear();}
    else fail("Assistant sent an unexpected message.");
}
void AssistantService::fail(const QString& message){m_timeout.stop();m_status=message;if(active()){m_state="failed";m_activeId.clear();m_contextIds.clear();emit requestStateChanged();}else if(m_connection!="available"){m_connection="unavailable";emit connectionStateChanged();emit requestStateChanged();}}
void AssistantService::timedOut(){fail(m_activeId.isEmpty()?"Assistant handshake timed out.":"Assistant timed out waiting for a response.");}
void AssistantService::processFinished(int,QProcess::ExitStatus){m_connection="unavailable";emit connectionStateChanged();if(active())fail("Assistant disconnected before a terminal result.");}
