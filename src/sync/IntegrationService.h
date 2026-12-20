#pragma once

#include <QElapsedTimer>
#include <QObject>
#include <QPointer>
#include <QUrl>
#include <QVariantList>
#include <functional>

class QNetworkAccessManager;
class QNetworkReply;

// The assistant can prefill a draft. Only explicit review in the desktop
// grants a single read or browser search. There is no publish or send method.
class IntegrationService final : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QVariantList providers READ providers NOTIFY providersChanged)
    Q_PROPERTY(QVariantList results READ results NOTIFY resultsChanged)
    Q_PROPERTY(QVariantMap preview READ preview NOTIFY previewChanged)
    Q_PROPERTY(QVariantList drafts READ drafts NOTIFY draftsChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    Q_PROPERTY(QString status READ status NOTIFY statusChanged)
public:
    using Browser = std::function<bool(const QUrl&)>;
    explicit IntegrationService(QObject* parent = nullptr, QNetworkAccessManager* network = nullptr,
                                Browser browser = {});
    ~IntegrationService() override;

    QVariantList providers() const;
    QVariantList results() const { return m_results; }
    QVariantMap preview() const { return m_preview; }
    QVariantList drafts() const;
    bool busy() const;
    QString status() const { return m_status; }

    Q_INVOKABLE bool setCredential(const QString& provider, const QString& token);
    Q_INVOKABLE bool disconnectProvider(const QString& provider);
    Q_INVOKABLE bool prepare(const QString& provider, const QString& query);
    Q_INVOKABLE bool prepareMessage(const QString& messageId);
    Q_INVOKABLE void discardPreview();
    Q_INVOKABLE bool confirm(const QString& approvalId);
    Q_INVOKABLE void cancel();
    Q_INVOKABLE void clearResults();
    Q_INVOKABLE QString compose(const QString& kind, const QString& source);
    Q_INVOKABLE QString saveDraft(const QString& id, const QString& kind, const QString& text);
    Q_INVOKABLE QString loadDraft(const QString& id);
    Q_INVOKABLE bool removeDraft(const QString& id);

signals:
    void providersChanged();
    void previewChanged();
    void resultsChanged();
    void draftsChanged();
    void busyChanged();
    void statusChanged();

private:
    bool stage(const QString& provider, const QString& query, bool message);
    void completed(QNetworkReply* reply, const QString& provider, bool message);
    void consume(QNetworkReply* reply);
    bool report(const QString& text, bool success = false);
    bool parseResults(const QString& provider, bool message);

    QNetworkAccessManager* m_network;
    Browser m_browser;
    QPointer<QNetworkReply> m_reply;
    QElapsedTimer m_reviewTime;
    QVariantMap m_preview;
    QVariantList m_results;
    QHash<QString, QString> m_state;
    QString m_status;
    QString m_resultProvider;
    QByteArray m_payload;
    bool m_oversized = false;
};
