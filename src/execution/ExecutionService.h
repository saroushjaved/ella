#pragma once
#include <QObject>
#include <QProcess>
#include <QTimer>

class ExecutionService final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString connectionState READ connectionState NOTIFY connectionStateChanged)
    Q_PROPERTY(QString taskState READ taskState NOTIFY taskStateChanged)
    Q_PROPERTY(QString statusMessage READ statusMessage NOTIFY taskStateChanged)
    Q_PROPERTY(QString resultText READ resultText NOTIFY taskStateChanged)
    Q_PROPERTY(int progress READ progress NOTIFY progressChanged)
    Q_PROPERTY(bool available READ available NOTIFY connectionStateChanged)
    Q_PROPERTY(bool active READ active NOTIFY taskStateChanged)
public:
    explicit ExecutionService(QObject* parent=nullptr);
    ~ExecutionService() override;
    QString connectionState() const { return m_connection; }
    QString taskState() const { return m_taskState; }
    QString statusMessage() const { return m_status; }
    QString resultText() const { return m_result; }
    int progress() const { return m_progress; }
    bool available() const { return m_connection == "available"; }
    bool active() const { return m_taskState == "running" || m_taskState == "cancelling"; }
    Q_INVOKABLE void startSimulation(const QString& task, const QString& scenario);
    Q_INVOKABLE void cancel();
signals:
    void connectionStateChanged(); void taskStateChanged(); void progressChanged();
private slots:
    void readOutput(); void processFinished(int, QProcess::ExitStatus); void timedOut();
private:
    void ensureStarted(); void send(const QJsonObject&); void handle(const QJsonObject&); void failOnce(const QString&);
    QString nextId(const QString& prefix); void setTaskState(const QString&, const QString& = {});
    QProcess m_process; QTimer m_timeout; QByteArray m_buffer; QString m_connection="starting";
    QString m_taskState="idle", m_status="Start a deterministic simulation.", m_result, m_activeId; int m_progress=0, m_lastSequence=0; quint64 m_counter=0;
};
