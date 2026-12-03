#pragma once
#include <QObject>
#include <QProcess>
#include <QTimer>
#include <QVariantMap>

class ExecutionService final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString connectionState READ connectionState NOTIFY connectionStateChanged)
    Q_PROPERTY(QString taskState READ taskState NOTIFY taskStateChanged)
    Q_PROPERTY(QString statusMessage READ statusMessage NOTIFY taskStateChanged)
    Q_PROPERTY(QString resultText READ resultText NOTIFY taskStateChanged)
    Q_PROPERTY(int progress READ progress NOTIFY progressChanged)
    Q_PROPERTY(bool available READ available NOTIFY connectionStateChanged)
    Q_PROPERTY(bool active READ active NOTIFY taskStateChanged)
    Q_PROPERTY(bool simulationMode READ simulationMode NOTIFY configurationChanged)
    Q_PROPERTY(QString backendLabel READ backendLabel NOTIFY configurationChanged)
    Q_PROPERTY(QVariantMap configuration READ configuration NOTIFY configurationChanged)
    Q_PROPERTY(QString conductorState READ conductorState NOTIFY conductorStateChanged)
    Q_PROPERTY(bool conductorOwned READ conductorOwned NOTIFY conductorStateChanged)
    Q_PROPERTY(QVariantList projects READ projects NOTIFY projectsChanged)
    Q_PROPERTY(QVariantMap projectSnapshot READ projectSnapshot NOTIFY projectSnapshotChanged)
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
    bool simulationMode() const { return m_simulationMode; }
    QString backendLabel() const { return m_simulationMode ? "Deterministic simulation" : "LocalForge project"; }
    QVariantMap configuration() const;
    QString conductorState() const { return m_conductorState; }
    bool conductorOwned() const { return m_conductor.state()!=QProcess::NotRunning; }
    QVariantList projects() const { return m_projects; }
    QVariantMap projectSnapshot() const { return m_projectSnapshot; }
    Q_INVOKABLE void startSimulation(const QString& task, const QString& scenario);
    Q_INVOKABLE void startTask(const QString& task, const QString& scenario, bool confirmed);
    Q_INVOKABLE void cancel();
    Q_INVOKABLE bool configureReal(const QString& stateRoot, const QString& assetsRoot, const QString& projectId, const QString& configFile);
    Q_INVOKABLE void useSimulation();
    Q_INVOKABLE bool startConductor();
    Q_INVOKABLE void stopOwnedConductor();
    Q_INVOKABLE void reconnect();
    Q_INVOKABLE void discoverProjects();
    Q_INVOKABLE bool selectProject(const QString& projectId);
    Q_INVOKABLE void prepareRealRun();
signals:
    void connectionStateChanged(); void taskStateChanged(); void progressChanged();
    void configurationChanged(); void conductorStateChanged();
    void projectsChanged();
    void projectSnapshotChanged();
private slots:
    void readOutput(); void processFinished(int, QProcess::ExitStatus); void timedOut(); void watchProjectSnapshot();
private:
    void ensureStarted(); void restartEndpoint(); void send(const QJsonObject&); void handle(const QJsonObject&); void failOnce(const QString&);
    QString nextId(const QString& prefix); void setTaskState(const QString&, const QString& = {}); void clearProjectSnapshot();
    QProcess m_process; QTimer m_timeout, m_snapshotWatch; QByteArray m_buffer; QString m_connection="starting";
    QString m_taskState="idle", m_status="Start a deterministic simulation.", m_result, m_activeId; int m_progress=0, m_lastSequence=0; quint64 m_counter=0;
    bool m_simulationMode=true;
    QString m_stateRoot, m_assetsRoot, m_projectId, m_configFile, m_conductorState="not started", m_catalogRequestId, m_snapshotRequestId;
    QProcess m_conductor;
    QVariantList m_projects;
    QVariantMap m_projectSnapshot;
    bool m_snapshotWatchRequest=false;
};
