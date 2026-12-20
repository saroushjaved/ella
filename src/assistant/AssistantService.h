#pragma once

#include <QObject>
#include <QProcess>
#include <QSet>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

class AssistantService final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString connectionState READ connectionState NOTIFY connectionStateChanged)
    Q_PROPERTY(QString requestState READ requestState NOTIFY requestStateChanged)
    Q_PROPERTY(QString statusMessage READ statusMessage NOTIFY requestStateChanged)
    Q_PROPERTY(QString errorCode READ errorCode NOTIFY requestStateChanged)
    Q_PROPERTY(QString answerText READ answerText NOTIFY answerChanged)
    Q_PROPERTY(QVariantList citations READ citations NOTIFY answerChanged)
    Q_PROPERTY(bool available READ available NOTIFY connectionStateChanged)
    Q_PROPERTY(bool active READ active NOTIFY requestStateChanged)
    Q_PROPERTY(QString responseProvider READ responseProvider NOTIFY answerChanged)
    Q_PROPERTY(QString responseModel READ responseModel NOTIFY answerChanged)
    Q_PROPERTY(bool simulationMode READ simulationMode NOTIFY configurationChanged)
    Q_PROPERTY(QVariantMap configuration READ configuration NOTIFY configurationChanged)
public:
    explicit AssistantService(QObject* parent=nullptr);
    ~AssistantService() override;
    QString connectionState() const { return m_connection; }
    QString requestState() const { return m_state; }
    QString statusMessage() const { return m_status; }
    QString errorCode() const { return m_errorCode; }
    QString answerText() const { return m_answer; }
    QVariantList citations() const { return m_citations; }
    bool available() const { return m_connection=="available"; }
    bool active() const { return m_state=="running" || m_state=="cancelling"; }
    QString responseProvider() const { return m_responseProvider; }
    QString responseModel() const { return m_responseModel; }
    bool simulationMode() const { return m_mode=="simulation"; }
    QVariantMap configuration() const;
    bool sendTurn(const QString& prompt, const QVariantList& contexts, const QVariantList& memories,
                  const QVariantMap& options, const QString& scenario = "success");
    QVariantMap turnMetadata() const { return m_turnMetadata; }
    QVariantList suppliedContexts() const { return m_suppliedContexts; }
    Q_INVOKABLE bool sendPrompt(const QString& prompt,const QVariantList& contexts={},const QVariantList& memories={},const QString& simulationScenario="success");
    Q_INVOKABLE void cancel();
    Q_INVOKABLE void reconnect();
    Q_INVOKABLE bool configureManaged(bool hybrid);
    Q_INVOKABLE bool configureLocal(const QString& baseUrl,const QString& model);
    Q_INVOKABLE bool configureCloud(const QString& model,const QString& apiKey);
    Q_INVOKABLE bool removeCloudCredential();
    Q_INVOKABLE void useSimulation();
signals:
    void connectionStateChanged();
    void requestStateChanged();
    void answerChanged();
    void configurationChanged();
private slots:
    void readOutput();
    void timedOut();
    void processFinished(int,QProcess::ExitStatus);
private:
    void ensureStarted();
    bool saveConfiguration(const QString& mode, const QString& model,
                           const QString& baseUrl, const QString& encryptedKey);
    bool send(const QJsonObject& value);
    void handle(const QJsonObject& value);
    void finish(const QString& state, const QString& message, const QString& code = {});
    void fail(const QString& message, const QString& code = "protocol_error");
    void disconnectEngine(const QString& message, const QString& code = "protocol_error");
    QString nextId(const QString& prefix);
    bool startWorker(const QString& root, QProcessEnvironment& environment, QStringList& arguments);
    void stopWorker();
    QString m_workerDevice;
    QProcess m_worker;
    QProcess m_process;
    QTimer m_timeout;
    QTimer m_overallTimeout;
    bool m_restartPending = false;
    QString m_errorCode;
    QString m_handshakeId;
    QByteArray m_buffer;
    QString m_connection="starting",m_state="idle",m_status="Starting deterministic assistant simulation.",m_answer,m_activeId;
    QVariantList m_citations;
    QVariantList m_suppliedContexts;
    QVariantMap m_turnMetadata;
    QString m_turnIntent;
    bool m_turnOptionsSupported = false;
    QSet<QString> m_contextIds;
    int m_lastSequence=0;
    quint64 m_counter=0;
    QString m_mode="simulation",m_baseUrl="http://127.0.0.1:8080/v1",m_model="Qwen3.5-9B-Q4_K_M",m_cloudKeyEncrypted;
    QString m_responseProvider,m_responseModel;
};
