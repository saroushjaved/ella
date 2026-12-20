#include "ProductivityDocuments.h"
#include "search/ContentExtractor.h"

#include <QBuffer>
#include <QFileInfo>
#include <QPdfDocument>
#include <QPdfSelection>
#include <QPdfWriter>
#include <QRegularExpression>
#include <QStringConverter>
#include <QTextDocument>
#include <QtCore/private/qzipwriter_p.h>

namespace {
constexpr int textLimit = 256 * 1024;
const QString xmlHead = QStringLiteral("<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>");
const QString rel = QStringLiteral("http://schemas.openxmlformats.org/officeDocument/2006/relationships");
const QString spreadsheet = QStringLiteral("http://schemas.openxmlformats.org/spreadsheetml/2006/main");

QString csvLine(QStringList cells, bool guardFormulas) {
    static const QRegularExpression prefix(R"(^\s*[=+@-])");
    static const QRegularExpression number(R"(^[+-]?[0-9]+(?:\.[0-9]+)?$)");
    for (auto& cell : cells) {
        if (guardFormulas && prefix.match(cell).hasMatch() && !number.match(cell).hasMatch())
            cell.prepend('\'');
        if (cell.contains(',') || cell.contains('"') || cell.contains('\n') || cell.contains('\r'))
            cell = '"' + cell.replace("\"", "\"\"") + '"';
    }
    return cells.join(',');
}

QList<QStringList> parseCsv(const QString& content) {
    QList<QStringList> rows;
    QStringList row;
    QString cell;
    bool quoted = false, closed = false;
    for (qsizetype i = 0; i < content.size(); ++i) {
        const auto ch = content[i];
        if (quoted) {
            if (ch != '"') cell += ch;
            else if (i + 1 < content.size() && content[i + 1] == '"') { ++i; cell += '"'; }
            else { quoted = false; closed = true; }
        } else if (ch == ',' || ch == '\n') {
            row.append(cell);
            cell.clear();
            closed = false;
            if (ch == '\n') { rows.append(row); row.clear(); }
        } else if (closed) return {};
        else if (ch == '"') {
            if (!cell.isEmpty()) return {};
            quoted = true;
        } else cell += ch;
        if (cell.size() > 32767 || row.size() >= 16384 || rows.size() > 10000) return {};
    }
    if (quoted) return {};
    if (!content.endsWith('\n')) { row.append(cell); rows.append(row); }
    return rows;
}

QString address(int col, int row) {
    QString result;
    while (col > 0) {
        --col;
        result.prepend(QChar('A' + col % 26));
        col /= 26;
    }
    return result + QString::number(row);
}

// Each package has a closed set of internal relationships. User data only
// enters escaped text nodes in the document, sheet or slide parts.
class Package {
public:
    explicit Package(QIODevice* output) : zip(output) {}
    void part(const QString& path, const QString& type, const QString& xml) {
        types += QStringLiteral("<Override PartName=\"/%1\" ContentType=\"application/vnd.openxmlformats-officedocument.%2+xml\"/>")
                 .arg(path, type);
        zip.addFile(path, (xmlHead + xml).toUtf8());
    }
    void links(const QString& path, const QList<QPair<QString, QString>>& links) {
        QString xml = xmlHead + "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">";
        int i = 0;
        for (const auto& link : links)
            xml += QStringLiteral("<Relationship Id=\"rId%1\" Type=\"%2/%3\" Target=\"%4\"/>")
                   .arg(++i).arg(rel, link.first, link.second);
        zip.addFile(path, (xml + "</Relationships>").toUtf8());
    }
    bool finish(const QString& mainPart) {
        links("_rels/.rels", {{"officeDocument", mainPart}});
        zip.addFile("[Content_Types].xml", (xmlHead +
            "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">"
            "<Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/>"
            "<Default Extension=\"xml\" ContentType=\"application/xml\"/>" + types + "</Types>").toUtf8());
        zip.close();
        return zip.status() == QZipWriter::NoError;
    }
private:
    QZipWriter zip;
    QString types;
};

bool word(Package& package, const QString& content) {
    QString xml = "<w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\"><w:body>";
    for (auto line : content.split('\n')) {
        const bool title = line.startsWith("# ");
        const bool heading = line.startsWith("## ");
        if (heading || title) line.remove(0, title ? 2 : 3);
        xml += QStringLiteral("<w:p><w:pPr><w:spacing w:after=\"120\"/></w:pPr><w:r><w:rPr>"
            "<w:rFonts w:ascii=\"Calibri\" w:hAnsi=\"Calibri\"/><w:sz w:val=\"%1\"/>").arg(title ? 42 : heading ? 30 : 23);
        if (heading || title) xml += "<w:b/><w:color w:val=\"63354E\"/>";
        xml += "</w:rPr><w:t xml:space=\"preserve\">" + line.toHtmlEscaped() + "</w:t></w:r></w:p>";
    }
    package.part("word/document.xml", "wordprocessingml.document.main", xml + "</w:body></w:document>");
    return package.finish("word/document.xml");
}

bool workbook(Package& package, const QList<QStringList>& rows) {
    package.part("xl/workbook.xml", "spreadsheetml.sheet.main",
        "<workbook xmlns=\"" + spreadsheet + "\" xmlns:r=\"" + rel +
        "\"><sheets><sheet name=\"Report\" sheetId=\"1\" r:id=\"rId1\"/></sheets></workbook>");
    package.links("xl/_rels/workbook.xml.rels", {{"worksheet", "worksheets/sheet1.xml"}});
    QString xml = "<worksheet xmlns=\"" + spreadsheet + "\"><sheetFormatPr defaultColWidth=\"19\" defaultRowHeight=\"16\"/><sheetData>";
    int row = 0;
    static const QRegularExpression numeric(R"(^-?(0|[1-9][0-9]*)(?:\.[0-9]+)?$)");
    for (const auto& values : rows) {
        xml += QStringLiteral("<row r=\"%1\">").arg(++row);
        int col = 0;
        for (const auto& cell : values) {
            xml += "<c r=\"" + address(++col, row) + "\"";
            if (cell.size() <= 15 && numeric.match(cell).hasMatch()) xml += "><v>" + cell + "</v></c>";
            else xml += " t=\"inlineStr\"><is><t xml:space=\"preserve\">" + cell.toHtmlEscaped() + "</t></is></c>";
        }
        xml += "</row>";
    }
    package.part("xl/worksheets/sheet1.xml", "spreadsheetml.worksheet", xml + "</sheetData></worksheet>");
    return package.finish("xl/workbook.xml");
}

const QString drawing = "http://schemas.openxmlformats.org/drawingml/2006/main";
const QString namespaces = " xmlns:p=\"http://schemas.openxmlformats.org/presentationml/2006/main\" xmlns:a=\"" +
                           drawing + "\" xmlns:r=\"" + rel + "\">";
const QString tree = "<p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/>"
                     "</p:nvGrpSpPr><p:grpSpPr/>";

QString slideTheme() {
    const QString fill = "<a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill>";
    const QString fonts = "<a:latin typeface=\"Calibri\"/><a:ea typeface=\"\"/><a:cs typeface=\"\"/>";
    QString xml = "<a:theme xmlns:a=\"" + drawing + "\" name=\"Dusk\"><a:themeElements><a:clrScheme name=\"Dusk\">";
    const QStringList keys{"dk1","lt1","dk2","lt2","accent1","accent2","accent3","accent4","accent5","accent6","hlink","folHlink"};
    const QStringList colors{"211820","FFFFFF","473144","FFF9F6","793F63","377262","6B719F","BD7750","807333","377987","315C8C","703450"};
    for (int i = 0; i < keys.size(); ++i)
        xml += QStringLiteral("<a:%1><a:srgbClr val=\"%2\"/></a:%1>").arg(keys[i], colors[i]);
    xml += "</a:clrScheme><a:fontScheme name=\"Dusk\"><a:majorFont>" + fonts + "</a:majorFont><a:minorFont>" +
        fonts + "</a:minorFont></a:fontScheme><a:fmtScheme name=\"Dusk\"><a:fillStyleLst>" + fill.repeated(3) +
        "</a:fillStyleLst><a:lnStyleLst>" + ("<a:ln w=\"12700\">" + fill + "</a:ln>").repeated(3) +
        "</a:lnStyleLst><a:effectStyleLst>" + QStringLiteral("<a:effectStyle><a:effectLst/></a:effectStyle>").repeated(3) +
        "</a:effectStyleLst><a:bgFillStyleLst>" + fill.repeated(3) +
        "</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>";
    return xml;
}

bool presentation(Package& package, const QStringList& slides) {
    package.part("ppt/theme/theme1.xml", "theme", slideTheme());
    package.part("ppt/slideMasters/slideMaster1.xml", "presentationml.slideMaster",
        "<p:sldMaster" + namespaces + "<p:cSld>" + tree + "</p:spTree></p:cSld>"
        "<p:clrMap bg1=\"lt1\" tx1=\"dk1\" bg2=\"lt2\" tx2=\"dk2\" accent1=\"accent1\" accent2=\"accent2\" "
        "accent3=\"accent3\" accent4=\"accent4\" accent5=\"accent5\" accent6=\"accent6\" hlink=\"hlink\" folHlink=\"folHlink\"/>"
        "<p:sldLayoutIdLst><p:sldLayoutId id=\"2147483649\" r:id=\"rId1\"/></p:sldLayoutIdLst></p:sldMaster>");
    package.links("ppt/slideMasters/_rels/slideMaster1.xml.rels",
                  {{"slideLayout","../slideLayouts/slideLayout1.xml"}, {"theme","../theme/theme1.xml"}});
    package.part("ppt/slideLayouts/slideLayout1.xml", "presentationml.slideLayout",
        "<p:sldLayout type=\"blank\"" + namespaces + "<p:cSld name=\"Blank\">" + tree + "</p:spTree></p:cSld></p:sldLayout>");
    package.links("ppt/slideLayouts/_rels/slideLayout1.xml.rels", {{"slideMaster","../slideMasters/slideMaster1.xml"}});
    QString xml = "<p:presentation" + namespaces +
        "<p:sldMasterIdLst><p:sldMasterId id=\"2147483648\" r:id=\"rId1\"/></p:sldMasterIdLst><p:sldIdLst>";
    QList<QPair<QString,QString>> links{{"slideMaster","slideMasters/slideMaster1.xml"}};
    int n = 0;
    for (const auto& content : slides) {
        ++n;
        const auto name = QStringLiteral("slide%1.xml").arg(n);
        xml += QStringLiteral("<p:sldId id=\"%1\" r:id=\"rId%2\"/>").arg(n + 255).arg(n + 1);
        links.append({"slide","slides/" + name});
        QString body = "<p:sld" + namespaces + "<p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val=\"FFF9F6\"/>"
            "</a:solidFill></p:bgPr></p:bg>" + tree +
            "<p:sp><p:nvSpPr><p:cNvPr id=\"2\" name=\"Slide text\"/><p:cNvSpPr txBox=\"1\"/><p:nvPr/></p:nvSpPr>"
            "<p:spPr><a:xfrm><a:off x=\"720000\" y=\"580000\"/><a:ext cx=\"10752000\" cy=\"5680000\"/></a:xfrm>"
            "<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>"
            "<p:txBody><a:bodyPr wrap=\"square\"><a:normAutofit/></a:bodyPr><a:lstStyle/>";
        bool heading = true;
        for (auto line : content.trimmed().split('\n')) {
            if (heading && line.startsWith("# ")) line.remove(0,2);
            body += QStringLiteral("<a:p><a:pPr><a:spcAft><a:spcPts val=\"700\"/></a:spcAft></a:pPr>"
                "<a:r><a:rPr sz=\"%1\" b=\"%2\"><a:solidFill><a:srgbClr val=\"%3\"/></a:solidFill>"
                "<a:latin typeface=\"Calibri\"/></a:rPr><a:t>%4</a:t></a:r></a:p>")
                .arg(heading ? 3400 : 1900).arg(heading ? 1 : 0)
                .arg(heading ? "793F63" : "211820", line.toHtmlEscaped());
            heading = false;
        }
        package.part("ppt/slides/" + name, "presentationml.slide",
                     body + "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>");
        package.links("ppt/slides/_rels/" + name + ".rels", {{"slideLayout","../slideLayouts/slideLayout1.xml"}});
    }
    package.links("ppt/_rels/presentation.xml.rels", links);
    package.part("ppt/presentation.xml", "presentationml.presentation.main", xml +
        "</p:sldIdLst><p:sldSz cx=\"12192000\" cy=\"6858000\"/><p:notesSz cx=\"6858000\" cy=\"9144000\"/></p:presentation>");
    return package.finish("ppt/presentation.xml");
}
}

namespace ProductivityDocuments {
bool supports(const QString& extension) {
    static const QStringList types{"md","txt","csv","docx","xlsx","pptx","pdf"};
    return types.contains(extension);
}

QByteArray render(const QString& extension, const QString& content, QString* error) {
    error->clear();
    static const QRegularExpression forbidden(R"([\x00-\x08\x0b\x0c\x0e-\x1f\x{fffe}\x{ffff}])");
    if (!supports(extension) || content.trimmed().isEmpty() || content.size() > textLimit ||
        !content.isValidUtf16() || forbidden.match(content).hasMatch()) {
        *error = "Use a supported format and 1 to 262144 printable characters.";
        return {};
    }
    QString text = content;
    text.replace("\r\n","\n").replace('\r','\n');
    if (extension == "md" || extension == "txt") return text.toUtf8();
    QList<QStringList> rows;
    if (extension == "csv" || extension == "xlsx") {
        rows = parseCsv(text);
        if (rows.isEmpty()) {
            *error = "Check CSV quoting, cell length and row count. At most 10000 rows are supported.";
            return {};
        }
        if (extension == "csv") {
            QStringList output;
            for (const auto& row : rows) output.append(csvLine(row, true));
            return (output.join("\r\n") + "\r\n").toUtf8();
        }
    }
    QByteArray bytes;
    QBuffer buffer(&bytes);
    if (!buffer.open(QIODevice::WriteOnly)) { *error = "Cannot prepare output."; return {}; }
    bool ok = false;
    if (extension == "pdf") {
        {
            QPdfWriter pdf(&buffer);
            pdf.setCreator("ELLA");
            pdf.setResolution(96);
            pdf.setPageSize(QPageSize(QPageSize::A4));
            pdf.setPageMargins(QMarginsF(20,20,20,20));
            QTextDocument document;
            document.setDefaultFont(QFont("Inter", 12));
            document.setPlainText(text);
            document.print(&pdf);
        }
        ok = bytes.startsWith("%PDF") && bytes.trimmed().endsWith("%%EOF");
    } else {
        Package package(&buffer);
        if (extension == "docx") ok = word(package, text);
        else if (extension == "xlsx") ok = workbook(package, rows);
        else {
            const auto slides = text.split("\n---\n");
            if (slides.size() > 100) { *error = "Use at most 100 slides."; return {}; }
            for (const auto& slide : slides) {
                if (slide.trimmed().isEmpty() || slide.size() > 700 || slide.count('\n') > 12) {
                    *error = "Each slide needs 1 to 700 characters over at most 13 lines. Split slides with --- on its own line.";
                    return {};
                }
            }
            ok = presentation(package, slides);
        }
    }
    if (!ok || bytes.isEmpty()) { *error = "Could not produce this document."; return {}; }
    return bytes;
}

QString extract(const QString& path, QString* error) {
    error->clear();
    const auto ext = QFileInfo(path).suffix().toLower();
    if (!supports(ext) || QFileInfo(path).size() > 32 * 1024 * 1024) {
        *error = "Choose a supported document up to 32 MiB.";
        return {};
    }
    QString text;
    if (ext == "txt" || ext == "md" || ext == "csv") {
        QFile file(path);
        if (!file.open(QIODevice::ReadOnly)) { *error = "Cannot open this file."; return {}; }
        QStringDecoder decoder(QStringDecoder::Utf8, QStringConverter::Flag::Stateless);
        text = decoder.decode(file.readAll());
        if (decoder.hasError() || file.error() != QFileDevice::NoError) {
            *error = "Choose a readable UTF-8 file.";
            return {};
        }
    } else if (ext == "pdf") {
        // No OCR subprocess or unreviewed external converter in this tool.
        QPdfDocument pdf;
        if (pdf.load(path) != QPdfDocument::Error::None || pdf.pageCount() > 400) {
            *error = "Choose a readable, unlocked PDF with at most 400 pages.";
            return {};
        }
        for (int i = 0; i < pdf.pageCount() && text.size() <= textLimit; ++i)
            text += pdf.getAllText(i).text() + "\n";
    } else {
        const auto result = ContentExtractor().extract(path, {}, ext);
        if (!result.error.isEmpty()) { *error = result.error; return {}; }
        if (ext == "docx") text = result.text;
        else {
            QStringList lines;
            for (const auto& item : result.passages) {
                const auto passage = item.toMap();
                lines.append(ext == "xlsx" ? csvLine(passage["cells"].toStringList(), false)
                                          : passage["text"].toString());
            }
            text = lines.join(ext == "pptx" ? "\n---\n" : "\n");
        }
    }
    if (text.trimmed().isEmpty() || text.size() > textLimit) {
        *error = "Document has no readable text or exceeds 262144 characters.";
        return {};
    }
    return text;
}
}
