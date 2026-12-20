#pragma once

#include <QObject>
#include <QDate>
#include <QTime>
#include <QVariantMap>
#include <QSqlDatabase>

class PersonalWorkspace final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList projects READ projects NOTIFY changed)
    Q_PROPERTY(QVariantMap current READ current NOTIFY changed)
    Q_PROPERTY(QVariantList tasks READ tasks NOTIFY changed)
    Q_PROPERTY(QVariantList documents READ documents NOTIFY changed)
    Q_PROPERTY(QVariantList notices READ notices NOTIFY changed)
    Q_PROPERTY(QVariantList routines READ routines NOTIFY changed)
    Q_PROPERTY(QString report READ report NOTIFY changed)
    Q_PROPERTY(QString error READ error NOTIFY changed)
public:
    explicit PersonalWorkspace(QObject *parent = nullptr);
    QVariantList projects() const;
    QVariantMap current() const;
    QVariantList tasks() const;
    QVariantList documents() const;
    QVariantList notices() const;
    QVariantList routines() const;
    QString report() const;
    QString error() const { return m_error; }

    Q_INVOKABLE bool saveProject(const QVariantMap &data);
    Q_INVOKABLE bool selectProject(const QString &id);
    Q_INVOKABLE bool archive(const QString &id, bool archived);
    Q_INVOKABLE bool record(const QString &kind, const QString &body);
    Q_INVOKABLE bool linkDocument(int fileId, bool link);
    Q_INVOKABLE QVariantList findDocuments(const QString &term) const;
    Q_INVOKABLE QVariantList searchSources(const QString &term) const;
    Q_INVOKABLE bool savePlan(const QString &expectedProject, const QStringList &steps);
    Q_INVOKABLE bool saveTask(const QVariantMap &data);
    Q_INVOKABLE bool moveTask(const QString &id, const QString &status);
    Q_INVOKABLE QVariantList history(const QString &id) const;
    Q_INVOKABLE bool schedule(const QString &kind, const QString &start, int interval, int limit, const QString &localTime = QStringLiteral("00:00"));
    Q_INVOKABLE bool dismiss(int id);
    Q_INVOKABLE void refresh() { emit changed(); }
    bool checkDue(QDate today = QDate::currentDate(), QTime localTime = QTime::currentTime());
signals:
    void changed();
    void projectChanged();
private:
    bool importBoard();
    QVariantList rows(const QString &sql, const QVariantList &args = {}) const;
    bool write(const QString &sql, const QVariantList &args = {});
    bool begin();
    bool finish(bool ok, const QString &error = {});
    bool reject(const QString &message);
    QString scope() const;
    QString summary(const QString &project, const QString &kind, QDate today) const;

    QSqlDatabase db;
    QString m_error;
};
