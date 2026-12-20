#include <QtTest>
#include <QtCore/private/qzipreader_p.h>
#include "core/ProductivityDocuments.h"
#include "core/ProductivityService.h"
#include <QXmlStreamReader>
#include <QFontDatabase>
#include <filesystem>

class ProductivityTests final : public QObject {
    Q_OBJECT
    QTemporaryDir data;
    QString root;
    QString path(const QString& name) const { return QDir(root).filePath(name); }
    void write(const QString& name,const QByteArray& bytes) {
        QFile file(path(name));
        QVERIFY(file.open(QIODevice::WriteOnly));
        QCOMPARE(file.write(bytes),bytes.size());
    }
    void wait(ProductivityService& service) {
        QTRY_VERIFY_WITH_TIMEOUT(!service.busy(),5000);
    }
private slots:
    void initTestCase() {
        QVERIFY(data.isValid());
        qputenv("ELLA_APP_DATA_DIR",data.filePath("profile").toUtf8());
        // Match the desktop's bundled font even under the offscreen Qt plugin.
        QVERIFY(QFontDatabase::addApplicationFont(QFINDTESTDATA("../src/ui/assets/fonts/Inter.ttf")) >= 0);
    }
    void init() {
        root = data.filePath(QUuid::createUuid().toString(QUuid::Id128));
        QVERIFY(QDir().mkpath(root));
    }
    void documentRoundTrip_data() {
        QTest::addColumn<QString>("ext");
        for (const auto* fmt : {"md","txt","csv","docx","xlsx","pptx","pdf"}) QTest::newRow(fmt) << QString(fmt);
    }
    void documentRoundTrip() {
        QFETCH(QString,ext);
        const QString name = "Report." + ext;
        const QString body = (ext == "csv" || ext == "xlsx") ? "Team,Cost\n\"Atlas, Inc\",19\n=SUM(A2),-9"
                               : ext == "pptx" ? "Atlas\nReview <A> & B\n---\nRecovery\nVerified result"
                                               : "Atlas\nReview <A> & B";
        ProductivityService service;
        service.chooseFolder(QUrl::fromLocalFile(root).toString());
        wait(service);
        QSignalSpy created(&service,&ProductivityService::documentCreated);
        service.previewDocument(name,body);
        wait(service);
        QCOMPARE(service.preview().size(),1);
        QVERIFY(!QFile::exists(path(name)));
        QCOMPARE(created.size(),0);
        service.apply();
        wait(service);
        QVERIFY2(QFile::exists(path(name)),qPrintable(service.status()));
        QVERIFY(service.canUndo());
        QCOMPARE(created.size(),1);
        QCOMPARE(created.first().first().toString(),path(name));
        if (ext.endsWith("x")) {
            QZipReader zip(path(name));
            QVERIFY(!zip.fileData("[Content_Types].xml").isEmpty());
            for (const auto& entry : zip.fileInfoList()) {
                QXmlStreamReader xml(zip.fileData(entry.filePath));
                while (!xml.atEnd()) xml.readNext();
                QVERIFY2(!xml.hasError(),qPrintable(entry.filePath + " " + xml.errorString()));
            }
            if (ext == "xlsx") QVERIFY(!zip.fileData("xl/worksheets/sheet1.xml").contains("<f>"));
        }
        QSignalSpy draft(&service,&ProductivityService::draftReady);
        service.loadDraft(name);
        wait(service);
        QVERIFY2(draft.size() == 1,qPrintable(service.status()));
        const auto args = draft.first();
        const auto content = args[1].toString();
        QVERIFY2(content.contains("Atlas"),qPrintable(content));
        if (ext == "csv") QVERIFY(content.contains("'=SUM"));
        if (ext == "xlsx") QCOMPARE(content,body);
        if (ext == "pptx") QCOMPARE(content,body);
        const auto revision = args[0].toString();
        service.previewDocument(revision,content + "\nChanged");
        wait(service);
        QCOMPARE(service.preview().size(),1);
        service.apply();
        wait(service);
        QVERIFY(QFile::exists(path(revision)));
        QString error;
        QVERIFY(ProductivityDocuments::extract(path(revision),&error).contains("Changed"));
        service.previewUndo();
        wait(service);
        QCOMPARE(service.preview().size(),1);
        service.apply();
        wait(service);
        QCOMPARE(created.size(),2);
        QVERIFY(!QFile::exists(path(revision)));
        QVERIFY(QFile::exists(path("Recovered drafts/" + revision)));
        QVERIFY(QFile::exists(path(name)));
    }
    void duplicateScanMoveAndRestartUndo() {
        write("first.txt","same");
        write("second.txt","same");
        write("other.txt","diff");
        {
            ProductivityService service;
            service.chooseFolder(root);
            wait(service);
            QCOMPARE(service.files().size(),3);
            int duplicates = 0;
            for (const auto& value : service.files())
                if (!value.toMap()["duplicateOf"].toString().isEmpty()) ++duplicates;
            QCOMPARE(duplicates,1);
            service.previewMove({"first.txt","other.txt"},"Sorted");
            wait(service);
            QCOMPARE(service.preview().size(),2);
            QVERIFY(!QFile::exists(path("Sorted")));
            service.apply();
            wait(service);
            QVERIFY(QFile::exists(path("Sorted/first.txt")));
            QVERIFY(QFile::exists(path("Sorted/other.txt")));
        }
        ProductivityService resumed;
        resumed.chooseFolder(root);
        wait(resumed);
        QVERIFY(resumed.canUndo());
        QVERIFY(QFile::rename(path("Sorted/first.txt"),path("first.txt"))); // Simulate partial reversal.
        resumed.previewUndo();
        wait(resumed);
        QCOMPARE(resumed.preview().size(),1);
        resumed.apply();
        wait(resumed);
        QVERIFY(QFile::exists(path("first.txt")));
        QVERIFY(QFile::exists(path("other.txt")));
        QVERIFY(!resumed.canUndo());
    }
    void pathPolicyAndStaleReview() {
        write("source.md","v1");
        ProductivityService service;
        service.chooseFolder(root);
        wait(service);
        service.apply();
        QVERIFY(!service.busy());
        for (const auto* name : {"../out.md","folder/file.md","C:\\out.md","a:stream.md","con.txt","file.cmd","source.md"}) {
            service.previewDocument(name,"content");
            wait(service);
            QVERIFY2(service.preview().isEmpty(),name);
        }
        service.previewRename("source.md","source.exe");
        wait(service);
        QVERIFY(service.preview().isEmpty());
        service.previewMove({"source.md"},"..");
        wait(service);
        QVERIFY(service.preview().isEmpty());
        service.previewRename("source.md","new.md");
        wait(service);
        QCOMPARE(service.preview().size(),1);
        write("source.md","v2");
        service.apply();
        wait(service);
        QVERIFY(!QFile::exists(path("new.md")));
        QVERIFY(!service.canUndo());
        service.previewRename("source.md","new.md");
        wait(service);
        service.apply();
        wait(service);
        QVERIFY(QFile::exists(path("new.md")));
        write("new.md","after");
        service.previewUndo();
        wait(service);
        QVERIFY(service.preview().isEmpty());
        QVERIFY(!QFile::exists(path("source.md")));
        service.previewDocument("cancelled.md","text");
        service.cancel();
        wait(service);
        QVERIFY(service.preview().isEmpty());
        service.apply();
        QVERIFY(!QFile::exists(path("cancelled.md")));
    }
    void invalidDocumentsRejected() {
        QString error;
        QVERIFY(ProductivityDocuments::render("xlsx","unclosed,\"row",&error).isEmpty());
        QVERIFY(!error.isEmpty());
        QVERIFY(ProductivityDocuments::render("docx",QString(1,QChar(1)),&error).isEmpty());
        QVERIFY(ProductivityDocuments::render("md",QString(262145,'x'),&error).isEmpty());
        QVERIFY(ProductivityDocuments::render("pptx",QString(701,'x'),&error).isEmpty());
    }
    void profileAndAliasesAreOutOfBounds() {
        const auto profile = data.filePath("profile");
        const auto nested = profile + "/reports/private";
        QVERIFY(QDir().mkpath(nested));
        QFile secret(nested + "/confidential.md");
        QVERIFY(secret.open(QIODevice::WriteOnly));
        QCOMPARE(secret.write("owner"),5);
        secret.close();
        ProductivityService service;
        for (const auto& folder : {profile,nested,root + "/../profile/reports/private"}) {
            service.chooseFolder(folder);
            wait(service);
            QVERIFY(service.folder().isEmpty());
            service.previewDocument("new.md","text");
            wait(service);
            QVERIFY(service.preview().isEmpty());
        }
        service.chooseFolder(data.path());
        wait(service);
        QFile outside(data.filePath("outside.md"));
        QVERIFY(outside.open(QIODevice::WriteOnly));
        QCOMPARE(outside.write("text"),4);
        outside.close();
        service.previewMove({"outside.md"},"profile");
        wait(service);
        QVERIFY(service.preview().isEmpty());
        std::error_code ec;
        std::filesystem::create_hard_link(QFileInfo(secret).filesystemFilePath(),QFileInfo(path("alias.md")).filesystemFilePath(),ec);
        if (!ec) {
            service.chooseFolder(root);
            wait(service);
            QVERIFY(service.files().isEmpty());
            service.previewRename("alias.md","changed.md");
            wait(service);
            QVERIFY(service.preview().isEmpty());
        }
    }
    void restoreRepeatedDraftWithoutClobbering() {
        ProductivityService service;
        service.chooseFolder(root);
        wait(service);
        for (const auto* text : {"first","second"}) {
            service.previewDocument("draft.md",text);
            wait(service);
            QCOMPARE(service.preview().size(),1);
            service.apply();
            wait(service);
            QVERIFY(QFile::exists(path("draft.md")));
            service.previewUndo();
            wait(service);
            QCOMPARE(service.preview().size(),1);
            service.apply();
            wait(service);
            QVERIFY(!QFile::exists(path("draft.md")));
        }
        QCOMPARE(QDir(path("Recovered drafts")).entryList(QDir::Files).size(),2);
        QFile original(path("Recovered drafts/draft.md"));
        QVERIFY(original.open(QIODevice::ReadOnly));
        QCOMPARE(original.readAll(),QByteArray("first"));
    }
};

QTEST_MAIN(ProductivityTests)
#include "ProductivityTests.moc"
