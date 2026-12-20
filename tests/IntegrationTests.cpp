#include "sync/IntegrationService.h"
#include <QtTest>
#include <QFile>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QQmlComponent>
#include <QQmlContext>
#include <QQmlEngine>
#include <QTemporaryDir>
#include <cstring>

namespace {
class ScriptedReply final : public QNetworkReply
{
public:
    ScriptedReply(const QNetworkRequest& request, const QByteArray& bytes, int status, bool stall,
                  QObject* parent) : QNetworkReply(parent), payload(bytes)
    {
        setRequest(request);
        setUrl(request.url());
        setAttribute(QNetworkRequest::HttpStatusCodeAttribute, status);
        open(ReadOnly | Unbuffered);
        if (!stall) QTimer::singleShot(0, this, [this] {
            if (isFinished()) return;
            emit readyRead();
            if (!isFinished()) {
                setFinished(true);
                emit finished();
            }
        });
    }
    void abort() override {
        if (isFinished()) return;
        setError(OperationCanceledError, "Cancelled");
        setFinished(true);
        emit finished();
    }
    qint64 bytesAvailable() const override { return payload.size() + QNetworkReply::bytesAvailable(); }
    qint64 readData(char* target, qint64 max) override {
        if (payload.isEmpty()) return -1;
        const qint64 length = qMin<qint64>(max, payload.size());
        std::memcpy(target, payload.constData(), size_t(length));
        payload.remove(0, length);
        return length;
    }
private:
    QByteArray payload;
};

class ScriptedNetwork final : public QNetworkAccessManager
{
public:
    QByteArray next;
    int status = 200;
    bool stall = false;
    QList<QNetworkRequest> sent;
    Operation lastOperation = UnknownOperation;
    QByteArray lastBody;
protected:
    QNetworkReply* createRequest(Operation operation, const QNetworkRequest& request, QIODevice* body) override {
        sent.append(request);
        lastOperation = operation;
        lastBody = body ? body->readAll() : QByteArray();
        return new ScriptedReply(request, next, status, stall, this);
    }
};
}

class IntegrationTests : public QObject
{
    Q_OBJECT
    std::unique_ptr<QTemporaryDir> profile;
private slots:
    void initTestCase() {
        qputenv("QT_QUICK_CONTROLS_STYLE", "Basic");
        const auto font = QFINDTESTDATA("../src/ui/assets/fonts/Inter.ttf");
        if (!font.isEmpty()) qputenv("QT_QPA_FONTDIR", QFileInfo(font).absolutePath().toUtf8());
    }
    void init() {
        profile = std::make_unique<QTemporaryDir>();
        QVERIFY(profile->isValid());
        qputenv("ELLA_APP_DATA_DIR", profile->path().toUtf8());
    }
    void cleanup() {
        qunsetenv("ELLA_APP_DATA_DIR");
        profile.reset();
    }
    void browserRequiresOneSpecificApprovalAndEscapesQuery() {
        ScriptedNetwork network;
        QList<QUrl> opened;
        IntegrationService svc(nullptr, &network, [&](const QUrl& url) { opened.append(url); return true; });
        QVERIFY(!svc.prepare("unknown", "test"));
        QVERIFY(!svc.prepare("gmail", "test"));
        QVERIFY(!svc.setCredential("browser", "ignored"));
        QVERIFY(svc.prepare("browser","first"));
        const auto old = svc.preview().value("id").toString();
        QVERIFY(svc.prepare("browser", "second"));
        QVERIFY(!svc.confirm(old));
        QVERIFY(svc.prepare("browser", "look up A&B + Ω"));
        const auto fresh = svc.preview().value("id").toString();
        QVERIFY(opened.isEmpty());
        QVERIFY(svc.confirm(fresh));
        QVERIFY(!svc.confirm(fresh));
        QCOMPARE(opened.size(), 1);
        QCOMPARE(opened.first().host(), QString("www.google.com"));
        QCOMPARE(opened.first().toEncoded(), QByteArray("https://www.google.com/search?q=look%20up%20A%26B%20%2B%20%CE%A9"));
        QVERIFY(network.sent.isEmpty());
    }
    void reads_data() {
        QTest::addColumn<QString>("provider");
        QTest::addColumn<QString>("host");
        QTest::addColumn<QByteArray>("response");
        QTest::newRow("gmail") << QString("gmail") << QString("gmail.googleapis.com")
                               << QByteArray(R"({"messages":[{"id":"Atlas"}]})");
        QTest::newRow("calendar") << QString("calendar") << QString("www.googleapis.com")
                                  << QByteArray(R"({"items":[{"start":{"date":"2027-01-03"},"summary":"Atlas"}]})");
        QTest::newRow("drive") << QString("drive") << QString("www.googleapis.com")
                               << QByteArray(R"({"files":[{"name":"Atlas"}]})");
        QTest::newRow("github") << QString("github") << QString("api.github.com")
                                << QByteArray(R"({"items":[{"title":"Atlas"}]})");
        QTest::newRow("notion") << QString("notion") << QString("api.notion.com")
                                << QByteArray(R"({"results":[{"properties":{"Name":{"title":[{"plain_text":"Atlas"}]}}}]})");
    }
    void reads() {
        QFETCH(QString, provider);
        QFETCH(QString, host);
        QFETCH(QByteArray, response);
        ScriptedNetwork network;
        network.next = response;
        {
            IntegrationService svc(nullptr, &network);
            QVERIFY(!svc.setCredential(provider, "bad\nkey"));
            QVERIFY(svc.setCredential(provider, "synthetic-token"));
            QVERIFY(svc.prepare(provider, "ignored"));
            const auto old = svc.preview().value("id").toString();
            QVERIFY(svc.setCredential(provider, "updated-test-token"));
            QVERIFY(!svc.confirm(old));
        }
        IntegrationService svc(nullptr, &network);
        QVERIFY(svc.prepare(provider,"one & two"));
        QVERIFY(network.sent.isEmpty());
        const auto id = svc.preview().value("id").toString();
        QVERIFY(svc.confirm(id));
        QTRY_VERIFY_WITH_TIMEOUT(!svc.busy(), 1000);
        QVERIFY(!svc.confirm(id));
        QCOMPARE(network.sent.size(), 1);
        const auto request = network.sent.first();
        QCOMPARE(request.url().host(), host);
        QCOMPARE(request.url().scheme(), QString("https"));
        QCOMPARE(request.rawHeader("Authorization"), QByteArray("Bearer updated-test-token"));
        QCOMPARE(request.attribute(QNetworkRequest::RedirectPolicyAttribute).toInt(), int(QNetworkRequest::ManualRedirectPolicy));
        QCOMPARE(network.lastOperation, provider == "notion" ? QNetworkAccessManager::PostOperation : QNetworkAccessManager::GetOperation);
        if (provider == "notion")
            QCOMPARE(QJsonDocument::fromJson(network.lastBody).object().value("query").toString(), QString("one & two"));
        QCOMPARE(svc.results().size(), 1);
        QVERIFY(svc.results().first().toMap().value("text").toString().contains("Atlas"));
        if (provider == "gmail") {
            QVERIFY(!svc.prepareMessage("different"));
            QVERIFY(!svc.prepareMessage("../anything"));
            QVERIFY(svc.prepareMessage("Atlas"));
            QCOMPARE(network.sent.size(), 1);
            network.next = R"({"id":"Atlas","snippet":"Please share the report tomorrow."})";
            QVERIFY(svc.confirm(svc.preview().value("id").toString()));
            QTRY_VERIFY_WITH_TIMEOUT(!svc.busy(), 1000);
            QCOMPARE(network.sent.size(), 2);
            QCOMPARE(svc.results().first().toMap().value("text").toString(), QString("Please share the report tomorrow."));
        }
        QFile file(profile->filePath("integrations.ini"));
        QVERIFY(file.open(QIODevice::ReadOnly));
        const auto contents = file.readAll();
        QVERIFY(!contents.contains("updated-test-token"));
        QVERIFY(!contents.contains("Atlas"));
        QVERIFY(!contents.contains("one & two"));
        file.close();
        QVERIFY(svc.disconnectProvider(provider));
        QVERIFY(svc.results().isEmpty());
        QVERIFY(!svc.prepare(provider,"third"));
    }
    void rejectsFailedOversizedStalledAndMalformedReplies() {
        ScriptedNetwork network;
        IntegrationService svc(nullptr, &network);
        QVERIFY(svc.setCredential("github","mock"));
        for (int status : {401, 302, 500, 200, 200}) {
            network.status = status;
            network.next = network.sent.size() == 4 ? QByteArray(1024*1024+1,'x') : QByteArray("bad");
            QVERIFY(svc.prepare("github","question"));
            QVERIFY(svc.confirm(svc.preview().value("id").toString()));
            QTRY_VERIFY_WITH_TIMEOUT(!svc.busy(), 1000);
            QVERIFY(svc.results().isEmpty());
        }
        QVERIFY(svc.status().contains("1 MiB"));
        network.stall = true;
        QVERIFY(svc.prepare("github","question"));
        QVERIFY(svc.confirm(svc.preview().value("id").toString()));
        QVERIFY(svc.busy());
        svc.cancel();
        QVERIFY(!svc.busy());
        QCOMPARE(network.sent.size(), 6);
    }
    void localDraftLifecycle() {
        ScriptedNetwork network;
        QString id;
        {
            IntegrationService svc(nullptr,&network);
            for (const auto& kind : QStringList{"Reply", "Summary", "Proposal", "Meeting", "Client update", "Follow-ups", "Action items"}) {
                const auto body = svc.compose(kind, "A new project.\nPlease send the Atlas handoff by Friday.\n> Older mail");
                QVERIFY(body.contains("Atlas"));
                QVERIFY(!body.contains("Older mail"));
            }
            QVERIFY(svc.compose("send", "No automation").isEmpty());
            QVERIFY(svc.saveDraft("../other", "Reply", "test").isEmpty());
            id = svc.saveDraft("", "Reply", "Synthetic Atlas draft");
            QVERIFY(!id.isEmpty());
            QCOMPARE(svc.saveDraft(id, "Reply", "Edited Atlas draft"), id);
        }
        IntegrationService again(nullptr,&network);
        QCOMPARE(again.drafts().size(), 1);
        QCOMPARE(again.loadDraft(id), QString("Edited Atlas draft"));
        QFile file(profile->filePath("integrations.ini"));
        QVERIFY(file.open(QIODevice::ReadOnly));
        QVERIFY(!file.readAll().contains("Atlas"));
        file.close();
        QVERIFY(again.removeDraft(id));
        QVERIFY(again.loadDraft(id).isEmpty());
        QVERIFY(again.drafts().isEmpty());
        QVERIFY(network.sent.isEmpty());
    }
    void dialogPreparesTextAndRetainsProviderSelection() {
        ScriptedNetwork network;
        IntegrationService service(nullptr, &network, [](const QUrl&) { return false; });
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("integrationService", &service);
        QQmlComponent component(&engine);
        const auto qml = QFINDTESTDATA("../src/ui/IntegrationsDialog.qml");
        QVERIFY(!qml.isEmpty());
        component.setData(R"(
            import QtQuick
            import QtQuick.Controls
            import "."
            ApplicationWindow {
                width: 1050; height: 720; visible: true
                property bool prepared: draftDialog.dirty
                IntegrationsDialog { id: draftDialog }
                Component.onCompleted: draftDialog.prepareDraft("Reply", "Please check the Atlas plan.")
            }
        )", QUrl::fromLocalFile(QFileInfo(qml).absolutePath() + "/ConnectorTest.qml"));
        QTRY_VERIFY_WITH_TIMEOUT(!component.isLoading(), 2000);
        QVERIFY2(component.isReady(), qPrintable(component.errorString()));
        std::unique_ptr<QObject> window(component.create());
        QVERIFY2(window, qPrintable(component.errorString()));
        QTRY_VERIFY_WITH_TIMEOUT(window->property("prepared").toBool(), 1000);
        auto* services = window->findChild<QObject*>("serviceSelector");
        QVERIFY(services);
        QCOMPARE(services->property("count").toInt(), 6);
        services->setProperty("currentIndex", 3);
        QVERIFY(service.setCredential("github","mock-token"));
        QCOMPARE(services->property("currentText").toString(), QString("GitHub"));
        QVERIFY(network.sent.isEmpty());
    }
};

QTEST_MAIN(IntegrationTests)
#include "IntegrationTests.moc"
