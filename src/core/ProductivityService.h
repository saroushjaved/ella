#pragma once

#include <QObject>
#include <QFutureWatcher>
#include <QVariantMap>
#include <atomic>
#include <functional>

class ProductivityService final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString folder READ folder NOTIFY changed)
    Q_PROPERTY(QString status READ status NOTIFY changed)
    Q_PROPERTY(QVariantList files READ files NOTIFY changed)
    Q_PROPERTY(QVariantList preview READ preview NOTIFY changed)
    Q_PROPERTY(bool busy READ busy NOTIFY changed)
    Q_PROPERTY(bool canUndo READ canUndo NOTIFY changed)
public:
    explicit ProductivityService(QObject *parent = nullptr);
    ~ProductivityService() override;
    QString folder() const { return m_folder; }
    QString status() const { return m_status; }
    QVariantList files() const { return m_files; }
    QVariantList preview() const { return m_preview; }
    bool busy() const { return m_busy; }
    bool canUndo() const { return m_canUndo; }

    Q_INVOKABLE void chooseFolder(const QString& path);
    Q_INVOKABLE void loadDraft(const QString& name);
    Q_INVOKABLE void previewDocument(const QString& name, const QString& text);
    Q_INVOKABLE void previewRename(const QString& from, const QString& to);
    Q_INVOKABLE void previewMove(const QStringList& files, const QString& child);
    Q_INVOKABLE void previewUndo();
    Q_INVOKABLE void apply();
    Q_INVOKABLE void cancel();
signals:
    void changed();
    void documentCreated(const QString& absolutePath);
    void draftReady(const QString& filename, const QString& content);
private:
    void start(const QString& label, std::function<QVariantMap()> operation);
    void previewChanges(const QStringList& names, const QString& child, const QString& rename);
    QFutureWatcher<QVariantMap> m_worker;
    QString m_folder, m_status;
    QVariantList m_files, m_preview;
    QByteArray m_bytes;
    bool m_busy = false, m_canUndo = false, m_undo = false;
    std::atomic_bool m_cancelled{false};
};
