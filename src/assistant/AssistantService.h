#pragma once

#include <QObject>
#include <QProcess>
#include <QSet>
#include <QTimer>
#include <QVariantList>

class AssistantService final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString connectionState READ connectionState NOTIFY connectionStateChanged)
    Q_PROPERTY(QString requestState READ requestState NOTIFY requestStateChanged)
    Q_PROPERTY(QString statusMessage READ statusMessage NOTIFY requestStateChanged)
    Q_PROPERTY(QString answerText READ answerText NOTIFY answerChanged)
    Q_PROPERTY(QVariantList citations READ citations NOTIFY answerChanged)
    Q_PROPERTY(bool available READ available NOTIFY connectionStateChanged)
    Q_PROPERTY(bool active READ active NOTIFY requestStateChanged)
public:
    explicit AssistantService(QObject* parent=nullptr);
    ~AssistantService() override;
    QString connectionState() const { return m_connection; }
    QString requestState() const { return m_state; }
    QString statusMessage() const { return m_status; }
    QString answerText() const { return m_answer; }
    QVariantList citations() const { return m_citations; }
    bool available() const { return m_connection=="available"; }
    bool active() const { return m_state=="running" || m_state=="cancelling"; }
    Q_INVOKABLE bool sendPrompt(const QString& prompt,const QVariantList& contexts={},const QVariantList& memories={},const QString& simulationScenario="success");
    Q_INVOKABLE void cancel();
    Q_INVOKABLE void reconnect();
signals:
    void connectionStateChanged();
    void requestStateChanged();
    void answerChanged();
private slots:
    void readOutput();
    void timedOut();
    void processFinished(int,QProcess::ExitStatus);
private:
    void ensureStarted();
    void send(const QJsonObject& value);
    void handle(const QJsonObject& value);
    void fail(const QString& message);
    QString nextId(const QString& prefix);
    QProcess m_process;
    QTimer m_timeout;
    QByteArray m_buffer;
    QString m_connection="starting",m_state="idle",m_status="Starting deterministic assistant simulation.",m_answer,m_activeId;
    QVariantList m_citations;
    QSet<QString> m_contextIds;
    int m_lastSequence=0;
    quint64 m_counter=0;
};
