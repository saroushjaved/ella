#include "IntegrationService.h"
#include "core/AppConfig.h"
#include "core/SecureStorage.h"

#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QRegularExpression>
#include <QSettings>
#include <QTimer>
#include <QUuid>
#include <algorithm>

namespace {
constexpr int MaxBytes = 1024 * 1024;
constexpr int MaxResults = 10;
constexpr int ApprovalMs = 60000;
constexpr int MaxDraftChars = 16384;
constexpr int MaxDrafts = 30;

struct Adapter {
    QString id, name, scope, endpoint;
};

const QList<Adapter> adapters{
    {"gmail", "Gmail", "Search message IDs and separately read a selected snippet · gmail.readonly",
     "https://gmail.googleapis.com/gmail/v1/users/me/messages"},
    {"calendar", "Google Calendar", "Read upcoming events on the primary calendar · calendar.events.readonly",
     "https://www.googleapis.com/calendar/v3/calendars/primary/events"},
    {"drive", "Google Drive", "Find file names and types · drive.metadata.readonly",
     "https://www.googleapis.com/drive/v3/files"},
    {"github", "GitHub", "Search issues and pull requests · read-only repository access",
     "https://api.github.com/search/issues"},
    {"notion", "Notion", "Find shared page titles · read content",
     "https://api.notion.com/v1/search"},
    {"browser", "Browser research", "Open a web search in the default browser · no stored credential",
     "https://www.google.com/search"}
};

const Adapter* findAdapter(const QString& id)
{
    for (const auto& adapter : adapters)
        if (adapter.id == id) return &adapter;
    return nullptr;
}

QString settingsFile()
{
    return QDir(AppConfig::appDataDirectory()).filePath("integrations.ini");
}

QString encoded(const QString& text)
{
    return QString::fromLatin1(QUrl::toPercentEncoding(text));
}

QString credentialKey(const QString& id)
{
    return "credentials/" + id;
}

QString newId()
{
    return QUuid::createUuid().toString(QUuid::WithoutBraces);
}

QString protect(const QString& text)
{
#ifdef Q_OS_WIN
    return SecureStorage::protect(text);
#else
    // SecureStorage's portable fallback is encoding only.
    Q_UNUSED(text);
    return {};
#endif
}

QString reveal(const QString& binding, const QString& data)
{
#ifdef Q_OS_WIN
    const QString clear = SecureStorage::unprotect(data);
    if (clear.startsWith(binding + "\n")) return clear.mid(binding.size() + 1);
#else
    Q_UNUSED(binding);
    Q_UNUSED(data);
#endif
    return {};
}

bool validToken(const QString& token)
{
    static const QRegularExpression tokenPattern(R"(^[A-Za-z0-9._~+/=-]{1,4096}\z)");
    return tokenPattern.match(token).hasMatch();
}

bool messageIdValid(const QString& value)
{
    static const QRegularExpression pattern(R"(^[a-zA-Z0-9_-]{1,128}\z)");
    return pattern.match(value).hasMatch();
}

bool validDraftId(const QString& value)
{
    const QUuid parsed(value);
    return !parsed.isNull() && parsed.toString(QUuid::WithoutBraces) == value;
}

const QStringList draftKinds{"Reply", "Summary", "Client update", "Proposal", "Meeting", "Follow-ups", "Action items"};
}

IntegrationService::IntegrationService(QObject* parent, QNetworkAccessManager* network, Browser browser)
    : QObject(parent),
      m_network(network ? network : new QNetworkAccessManager(this)),
      m_browser(browser ? std::move(browser) : Browser(QDesktopServices::openUrl))
{
}

IntegrationService::~IntegrationService()
{
    if (m_reply) {
        m_reply->disconnect(this);
        m_reply->abort();
        m_reply->deleteLater();
    }
}

bool IntegrationService::busy() const
{
    return !m_reply.isNull();
}

bool IntegrationService::report(const QString& text, bool success)
{
    m_status = text;
    emit statusChanged();
    return success;
}

QVariantList IntegrationService::providers() const
{
    QSettings settings(settingsFile(), QSettings::IniFormat);
    QVariantList rows;
    for (const auto& adapter : adapters) {
        const bool browser = adapter.id == "browser";
        const bool stored = !browser && settings.contains(credentialKey(adapter.id));
        const auto state = browser ? QString("Available on request")
            : stored ? m_state.value(adapter.id, "Credential stored · unchecked") : QString("Disconnected");
        rows << QVariantMap{{"id", adapter.id}, {"name", adapter.name}, {"scope", adapter.scope},
                            {"stored", stored}, {"state", state}, {"host", QUrl(adapter.endpoint).host()}};
    }
    return rows;
}

bool IntegrationService::setCredential(const QString& provider, const QString& token)
{
    if (busy()) return report("Cancel the current request before replacing a credential.");
    if (!findAdapter(provider) || provider == "browser" || !validToken(token))
        return report("Enter a valid access token for the selected service.");
    const auto encrypted = protect(provider + "\n" + token);
    if (encrypted.isEmpty()) return report("Windows could not protect the credential.");
    QSettings settings(settingsFile(), QSettings::IniFormat);
    settings.setValue(credentialKey(provider), encrypted);
    settings.sync();
    if (settings.status() != QSettings::NoError) return report("Could not save the credential.");
    m_state.remove(provider);
    clearResults();
    emit providersChanged();
    return report("Credential stored for this Windows account. No request has been sent.", true);
}

bool IntegrationService::disconnectProvider(const QString& provider)
{
    if (!findAdapter(provider) || provider == "browser") return report("Select an account first.");
    cancel();
    QSettings settings(settingsFile(), QSettings::IniFormat);
    settings.remove(credentialKey(provider));
    settings.sync();
    if (settings.status() != QSettings::NoError) return report("Could not remove the credential.");
    m_state.remove(provider);
    clearResults();
    emit providersChanged();
    return report("Local credential removed. Revoke the token at the provider if needed.", true);
}

void IntegrationService::discardPreview()
{
    m_reviewTime.invalidate();
    m_preview.clear();
    emit previewChanged();
}

void IntegrationService::clearResults()
{
    discardPreview();
    m_resultProvider.clear();
    m_results.clear();
    emit resultsChanged();
}

bool IntegrationService::prepare(const QString& provider, const QString& query)
{
    return stage(provider, query.trimmed(), false);
}

bool IntegrationService::prepareMessage(const QString& messageId)
{
    if (m_resultProvider == "gmail" && messageIdValid(messageId)) {
        for (const auto& row : std::as_const(m_results))
            if (row.toMap().value("messageId").toString() == messageId)
                return stage("gmail", messageId, true);
    }
    discardPreview();
    return report("Choose a message from the latest Gmail search.");
}

bool IntegrationService::stage(const QString& provider, const QString& query, bool message)
{
    discardPreview();
    if (busy()) return report("Wait for the current request or cancel it.");
    const auto* adapter = findAdapter(provider);
    static const QRegularExpression controls("[\\x00-\\x1f\\x7f]");
    if (!adapter || query.isEmpty() || query.size() > 256 || controls.match(query).hasMatch())
        return report("Enter a single search term or phrase up to 256 characters.");
    const auto key = credentialKey(provider);
    QSettings settings(settingsFile(), QSettings::IniFormat);
    if (provider != "browser" && !settings.contains(key))
        return report("Save a read-only token first.");
    const QString id = newId();
    m_preview = {{"id", id}, {"provider", provider}, {"name", adapter->name}, {"query", query},
                 {"host", QUrl(adapter->endpoint).host()}, {"message", message}};
    m_reviewTime.start();
    QTimer::singleShot(ApprovalMs, this, [this, id] {
        if (m_preview.value("id") == id) {
            discardPreview();
            report("The review expired. Preview the search again.");
        }
    });
    emit previewChanged();
    return report("Review the destination and exact text before granting one request.", true);
}

bool IntegrationService::confirm(const QString& approvalId)
{
    if (busy() || approvalId.isEmpty() || m_preview.value("id") != approvalId ||
        !m_reviewTime.isValid() || m_reviewTime.hasExpired(ApprovalMs)) {
        discardPreview();
        return report("This approval is unavailable. Review a new request.");
    }
    const QString provider = m_preview.value("provider").toString();
    const QString query = m_preview.value("query").toString();
    const bool message = m_preview.value("message").toBool();
    clearResults();
    const auto* adapter = findAdapter(provider);
    if (!adapter) return report("Unknown destination.");
    QString url = adapter->endpoint;
    if (provider == "browser") {
        const bool ok = m_browser(QUrl(url + "?q=" + encoded(query)));
        return report(ok ? "Opened the requested search in your browser." : "Could not open the browser.", ok);
    }
    QSettings settings(settingsFile(), QSettings::IniFormat);
    const auto token = reveal(provider, settings.value(credentialKey(provider)).toString());
    if (!validToken(token)) return report("The credential is unavailable. Replace the stored token.");

    QByteArray body;
    if (provider == "gmail") {
        url += message ? "/" + encoded(query) + "?format=metadata&fields=id,snippet"
                       : "?maxResults=10&q=" + encoded(query);
    } else if (provider == "calendar") {
        url += "?maxResults=10&singleEvents=true&orderBy=startTime&timeMin="
            + encoded(QDateTime::currentDateTimeUtc().toString(Qt::ISODate)) + "&q=" + encoded(query);
    } else if (provider == "drive") {
        QString escaped = query;
        escaped.replace("\\", "\\\\").replace("'", "\\'");
        url += "?pageSize=10&fields=files(id,name,mimeType)&q="
            + encoded("trashed = false and name contains '" + escaped + "'");
    } else if (provider == "github") {
        url += "?per_page=10&q=" + encoded(query);
    } else if (provider == "notion") {
        body = QJsonDocument(QJsonObject{{"query", query}, {"page_size", MaxResults},
            {"filter", QJsonObject{{"property","object"}, {"value","page"}}}}).toJson(QJsonDocument::Compact);
    } else {
        return report("Unsupported read operation.");
    }
    QNetworkRequest request{QUrl(url)};
    request.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
    request.setAttribute(QNetworkRequest::CookieLoadControlAttribute, QNetworkRequest::Manual);
    request.setAttribute(QNetworkRequest::CookieSaveControlAttribute, QNetworkRequest::Manual);
    request.setAttribute(QNetworkRequest::AuthenticationReuseAttribute, QNetworkRequest::Manual);
    request.setTransferTimeout(15000);
    request.setRawHeader("Authorization", "Bearer " + token.toUtf8());
    request.setRawHeader("User-Agent", "ELLA-Desktop");
    request.setRawHeader("Accept", "application/json");
    if (provider == "notion") {
        request.setRawHeader("Notion-Version", "2022-06-28");
        request.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
    }
    m_payload.clear();
    m_oversized = false;
    auto* reply = body.isEmpty() ? m_network->get(request) : m_network->post(request, body);
    m_reply = reply;
    reply->setReadBufferSize(MaxBytes + 1);
    connect(reply, &QNetworkReply::readyRead, this, [this, reply] { consume(reply); });
    connect(reply, &QNetworkReply::finished, this, [this, provider, message, reply] {
        completed(reply, provider, message);
    });
    QTimer::singleShot(20000, this, [this, request = QPointer<QNetworkReply>(reply)] {
        if (request && m_reply == request) {
            cancel();
            report("The search timed out. Review a new search to retry.");
        }
    });
    emit busyChanged();
    return report("Waiting for " + adapter->name + "…", true);
}

void IntegrationService::cancel()
{
    discardPreview();
    if (!m_reply) return;
    auto* reply = m_reply.data();
    m_reply.clear();
    m_payload.clear();
    reply->disconnect(this);
    reply->abort();
    reply->deleteLater();
    emit busyChanged();
    report("Request cancelled. The service may already have received the search.");
}

void IntegrationService::consume(QNetworkReply* reply)
{
    if (m_reply != reply || m_oversized) return;
    m_payload += reply->read(MaxBytes + 1 - m_payload.size());
    if (m_payload.size() > MaxBytes) {
        m_oversized = true;
        if (!reply->isFinished()) reply->abort();
    }
}

void IntegrationService::completed(QNetworkReply* reply, const QString& provider, bool message)
{
    if (m_reply != reply) return;
    if (reply->bytesAvailable()) consume(reply);
    m_reply.clear();
    reply->deleteLater();
    const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    if (m_oversized) {
        report("The response exceeds 1 MiB. Try a narrower search.");
    } else if (status == 401 || status == 403) {
        m_state[provider] = "Access denied";
        report("Check the token expiry and read permissions.");
    } else if (status != 200 || reply->error() != QNetworkReply::NoError) {
        m_state[provider] = "Last request failed";
        report("The service did not return a successful response. No redirect was followed.");
    } else if (!parseResults(provider, message)) {
        m_state[provider] = "Unexpected response";
        report("The response was not in the expected format.");
    } else {
        m_resultProvider = provider;
        m_state[provider] = "Last read succeeded";
        report(m_results.isEmpty() ? "No matches." : "Results are temporary. Only saved drafts persist.", true);
    }
    m_payload.clear();
    emit providersChanged();
    emit resultsChanged();
    emit busyChanged();
}

bool IntegrationService::parseResults(const QString& provider, bool message)
{
    const auto doc = QJsonDocument::fromJson(m_payload);
    if (!doc.isObject()) return false;
    const auto root = doc.object();
    if (root.contains("error")) return false;
    if (message) {
        const auto snippet = root.value("snippet").toString().trimmed();
        if (snippet.isEmpty()) return false;
        m_results << QVariantMap{{"text", snippet.left(2048)}};
        return true;
    }
    const auto key = provider == "gmail" ? "messages" : provider == "drive" ? "files"
        : provider == "notion" ? "results" : "items";
    if (provider == "gmail" && !root.contains(key) && root.value("resultSizeEstimate").toInt(-1) == 0)
        return true;
    if (!root.value(key).isArray()) return false;
    QVariantList results;
    for (const auto& item : root.value(key).toArray()) {
        if (results.size() >= MaxResults) break;
        if (!item.isObject()) return false;
        const auto row = item.toObject();
        QString description, messageId;
        if (provider == "gmail") {
            messageId = row.value("id").toString();
            if (!messageIdValid(messageId)) return false;
            description = "Message " + messageId;
        } else if (provider == "calendar") {
            const auto start = row.value("start").toObject();
            const auto date = start.value("dateTime").toString(start.value("date").toString());
            if (date.isEmpty()) return false;
            description = date + " · " + row.value("summary").toString("Busy");
        } else if (provider == "drive") {
            description = row.value("name").toString();
        } else if (provider == "github") {
            description = row.value("title").toString();
        } else if (provider == "notion") {
            const auto properties = row.value("properties").toObject();
            for (const auto& prop : properties) {
                if (!prop.toObject().contains("title")) continue;
                for (const auto& part : prop.toObject().value("title").toArray())
                    description += part.toObject().value("plain_text").toString();
                if (description.isEmpty()) description = "Untitled page";
                break;
            }
        }
        if (description.trimmed().isEmpty()) return false;
        results << QVariantMap{{"text", description.left(1024)}, {"messageId", messageId}};
    }
    m_results = results;
    return true;
}

QString IntegrationService::compose(const QString& kind, const QString& source)
{
    if (!draftKinds.contains(kind) || source.trimmed().isEmpty() || source.size() > MaxDraftChars) {
        report("Select a draft type and enter up to 16,384 characters.");
        return {};
    }
    static const QRegularExpression split(R"((?<=[.!?])\s+|[\r\n]+)");
    static const QRegularExpression action(
        R"(\b(please|can you|could you|must|shall|need(?:s)? to|should|action|todo|send|prepare|review|deliver|confirm|schedule|follow[ -]?up|due|by|deadline|before|next steps?)\b|\?$)",
        QRegularExpression::CaseInsensitiveOption);
    QStringList highlights, commitments;
    for (const auto& fragment : source.split(split, Qt::SkipEmptyParts)) {
        const auto sentence = fragment.simplified();
        if (sentence.isEmpty() || sentence.startsWith('>')) continue;
        if (highlights.size() < 3 && !highlights.contains(sentence.left(500)))
            highlights << sentence.left(500);
        if (action.match(sentence).hasMatch() && commitments.size() < 12 && !commitments.contains(sentence.left(500)))
            commitments << sentence.left(500);
    }
    if (highlights.isEmpty()) {
        report("Enter some unquoted text to prepare a draft.");
        return {};
    }
    const auto summary = highlights.join(" ");
    const auto items = commitments.isEmpty() ? QString("No explicit requests or deadlines found.")
                                             : "• " + commitments.join("\n• ");
    QString text;
    if (kind == "Summary")
        text = summary + "\n\nRequests and dates\n" + items;
    else if (kind == "Action items" || kind == "Follow-ups")
        text = kind + "\n\n" + items;
    else if (kind == "Meeting")
        text = "Meeting brief\n\n" + summary + "\n\nTopics to resolve\n" + items
            + "\n\nBefore closing, confirm owners, due dates and how to share the outcome.";
    else if (kind == "Proposal")
        text = "Proposed scope\n\n" + summary + "\n\nRequirements to confirm\n" + items
            + "\n\nApproach\nReview the inputs, agree on acceptance criteria and deliver the work for review."
              "\n\nTiming and fees\nTo be agreed after confirming scope and dependencies.";
    else if (kind == "Client update")
        text = "Hello,\n\nHere is the latest update.\n\n" + summary
            + (commitments.isEmpty() ? QString() : "\n\nOpen points\n" + items)
            + "\n\nPlease let me know if any priorities have changed.\n\nThank you";
    else
        text = "Hello,\n\nThank you for the details. I understand the main points are as follows.\n\n"
            + (commitments.isEmpty() ? summary : items)
            + "\n\nCould you confirm the priorities and any timing constraints?\n\nThank you";
    report("Draft prepared locally. Check wording, dates and commitments before using it.", true);
    return text;
}

QVariantList IntegrationService::drafts() const
{
    QSettings settings(settingsFile(), QSettings::IniFormat);
    settings.beginGroup("drafts");
    QVariantList rows;
    for (const auto& key : settings.childGroups()) {
        const auto kind = settings.value(key + "/kind").toString();
        if (!validDraftId(key) || !draftKinds.contains(kind)) continue;
        rows << QVariantMap{{"id", key}, {"kind", kind}, {"updated", settings.value(key + "/updated")}};
    }
    std::sort(rows.begin(), rows.end(), [](const QVariant& first, const QVariant& second){
        return first.toMap().value("updated").toString() > second.toMap().value("updated").toString();
    });
    return rows;
}

QString IntegrationService::saveDraft(const QString& id, const QString& kind, const QString& text)
{
    QSettings settings(settingsFile(), QSettings::IniFormat);
    if (!draftKinds.contains(kind) || text.trimmed().isEmpty() || text.size() > MaxDraftChars ||
        (!id.isEmpty() && (!validDraftId(id) || !settings.contains("drafts/" + id + "/body")))) {
        report("Choose a valid draft and enter up to 16,384 characters.");
        return {};
    }
    if (id.isEmpty() && drafts().size() >= MaxDrafts) {
        report("Remove a saved draft before adding another. You can keep up to 30.");
        return {};
    }
    const auto key = id.isEmpty() ? newId() : id;
    const auto ciphertext = protect(key + "\n" + text);
    if (ciphertext.isEmpty()) {
        report("Windows could not protect the draft.");
        return {};
    }
    settings.beginGroup("drafts/" + key);
    settings.setValue("body", ciphertext);
    settings.setValue("kind", kind);
    settings.setValue("updated", QDateTime::currentDateTimeUtc().toString(Qt::ISODateWithMs));
    settings.sync();
    if (settings.status() != QSettings::NoError) {
        report("Could not save this draft.");
        return {};
    }
    emit draftsChanged();
    report("Saved a local draft for this Windows account.", true);
    return key;
}

QString IntegrationService::loadDraft(const QString& id)
{
    QSettings settings(settingsFile(), QSettings::IniFormat);
    const auto text = !validDraftId(id) ? QString() :
        reveal(id, settings.value("drafts/" + id + "/body").toString());
    if (text.isEmpty()) report("This draft is missing or cannot be decrypted.");
    else report("Opened the saved draft.", true);
    return text;
}

bool IntegrationService::removeDraft(const QString& id)
{
    QSettings settings(settingsFile(), QSettings::IniFormat);
    if (!validDraftId(id) || !settings.contains("drafts/" + id + "/body"))
        return report("Choose an existing draft.");
    settings.remove("drafts/" + id);
    settings.sync();
    if (settings.status() != QSettings::NoError) return report("Could not remove this draft.");
    emit draftsChanged();
    return report("Draft removed.", true);
}
