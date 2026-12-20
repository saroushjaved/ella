#pragma once

#include "ContentExtractor.h"

#include <QHash>
#include <QRegularExpression>
#include <QXmlStreamReader>
#include <QtCore/private/qzipreader_p.h>

// Only read bounded XML members directly in memory. Never resolve external
// references, invoke Office or evaluate formulas. Formula values are caches.
namespace WorkbookExtractor {
using Result = ContentExtractor::Result;

inline Result failure(const QString& message) {
    return {{}, "xlsx-xml", message, {}};
}

inline Result read(const QString& path) {
    QZipReader archive(path);
    const auto entries=archive.fileInfoList();
    if (!archive.isReadable() || archive.status()!=QZipReader::NoError || entries.size()>10000)
        return failure("Cannot open XLSX. Check for encryption or damage.");
    static const QRegularExpression sheetPattern(R"(^xl/worksheets/sheet([0-9]{1,8})\.xml$)");
    QHash<QString,qint64> sizes;
    QStringList worksheets;
    qint64 totalBytes=0;
    for (const auto& entry:entries) {
        auto name=entry.filePath;
        const bool sheet=sheetPattern.match(name).hasMatch();
        if (!sheet && name!="xl/sharedStrings.xml" && name!="xl/workbook.xml"
                   && name!="xl/_rels/workbook.xml.rels") continue;
        if (!entry.isFile || entry.isSymLink || entry.size<=0 || sizes.contains(name)
                || entry.size>16*1024*1024 || (totalBytes+=entry.size)>64*1024*1024)
            return failure("Unsafe or oversized XLSX members. Limit XML parts to 16 MiB each and 64 MiB total.");
        sizes.insert(name,entry.size);
        if (sheet) worksheets.append(name);
    }
    if (worksheets.isEmpty() || worksheets.size()>512)
        return failure("XLSX requires between 1 and 512 worksheets.");

    auto parse=[&](const QString& name, auto visit) {
        const auto data=archive.fileData(name);
        if (data.size()!=sizes.value(name) || archive.status()!=QZipReader::NoError) return false;
        QXmlStreamReader xml(data);
        while (!xml.atEnd()) {
            xml.readNext();
            if (xml.isDTD() || xml.isEntityReference() || !visit(xml)) return false;
        }
        return !xml.hasError();
    };
    std::sort(worksheets.begin(),worksheets.end(),[](const auto& a,const auto& b){
        return sheetPattern.match(a).captured(1).toInt()<sheetPattern.match(b).captured(1).toInt();
    });
    QHash<QString,QString> sheetNames;
    if (sizes.contains("xl/workbook.xml") && sizes.contains("xl/_rels/workbook.xml.rels")) {
        QHash<QString,QString> targets;
        if (!parse("xl/_rels/workbook.xml.rels",[&](QXmlStreamReader& xml){
            if (xml.isStartElement() && xml.name()==u"Relationship") {
                const auto attrs=xml.attributes();
                if (attrs.value("TargetMode")==u"External") return true;
                QString target=attrs.value("Target").toString();
                target=target.startsWith('/') ? target.mid(1) : "xl/"+target;
                if (sheetPattern.match(target).hasMatch() && sizes.contains(target)) {
                    const auto id=attrs.value("Id").toString();
                    if (id.isEmpty() || targets.contains(id) || targets.size()>=512) return false;
                    targets.insert(id,target);
                }
            }
            return true;
        })) return failure("Malformed XLSX workbook relationships.");
        QStringList ordered;
        if (!parse("xl/workbook.xml",[&](QXmlStreamReader& xml){
            if (xml.isStartElement() && xml.name()==u"sheet") {
                const auto attrs=xml.attributes();
                QString id;
                for (const auto& a:attrs) if (a.name()==u"id") id=a.value().toString();
                const auto target=targets.value(id);
                if (target.isEmpty()) return true; // chartsheets, not worksheets
                const QString name=attrs.value("name").toString();
                if (name.isEmpty() || name.size()>128 || sheetNames.contains(target)) return false;
                ordered.append(target);
                sheetNames.insert(target,name);
            }
            return true;
        }) || ordered.isEmpty()) return failure("No readable worksheet mapping in XLSX.");
        worksheets=ordered;
    }

    QStringList shared;
    if (sizes.contains("xl/sharedStrings.xml")) {
        QString text;
        bool entry=false;
        if (!parse("xl/sharedStrings.xml",[&](QXmlStreamReader& xml){
            if (xml.isStartElement() && xml.name()==u"si") {entry=true;text.clear();}
            else if (xml.isStartElement() && xml.name()==u"rPh") xml.skipCurrentElement();
            else if (entry && xml.isStartElement() && xml.name()==u"t") text+=xml.readElementText();
            else if (xml.isEndElement() && xml.name()==u"si") {
                if (!entry || shared.size()>=200000 || text.size()>32767) return false;
                shared.append(text);entry=false;
            }
            return true;
        })) return failure("Malformed or oversized XLSX shared strings.");
    }

    Result result;
    result.extractor="xlsx-xml";
    qsizetype cellCount=0, chars=0;
    static const QRegularExpression reference(R"(^([A-Z]{1,3})([1-9][0-9]{0,6})$)");
    for (const auto& path:worksheets) {
        const QString name=sheetNames.value(path,"Sheet "+sheetPattern.match(path).captured(1));
        int row=0;
        bool inRow=false,inCell=false;
        QStringList cells;
        QString value,kind;
        if (!parse(path,[&](QXmlStreamReader& xml) {
            if (xml.isStartElement()) {
                if (xml.name()==u"row") {
                    if (inRow) return false;
                    const auto number=xml.attributes().value("r");
                    const int next=number.isEmpty() ? row+1 : number.toInt();
                    if (next<=row || next>1048576) return false;
                    row=next; inRow=true; cells.clear();
                } else if (xml.name()==u"c") {
                    if (!inRow || inCell) return false;
                    const QString ref=xml.attributes().value("r").toString();
                    int column=cells.size()+1;
                    if (!ref.isEmpty()) {
                        const auto match=reference.match(ref);
                        if (!match.hasMatch() || match.captured(2).toInt()!=row) return false;
                        column=0;
                        for (const auto ch:match.captured(1)) column=column*26+(ch.unicode()-'A'+1);
                    }
                    if (column<=cells.size() || column>16384 || (cellCount+=column-cells.size())>500000)
                        return false;
                    while (cells.size()<column-1) cells.append(QString());
                    kind=xml.attributes().value("t").toString();
                    value.clear(); inCell=true;
                } else if (inCell && xml.name()==u"rPh") xml.skipCurrentElement();
                else if (inCell && ((kind=="inlineStr" && xml.name()==u"t") || xml.name()==u"v"))
                    value+=xml.readElementText();
            } else if (xml.isEndElement() && xml.name()==u"c") {
                if (!inCell) return false;
                if (kind=="s" && !value.isEmpty()) {
                    bool ok=false;
                    const int index=value.toInt(&ok);
                    if (!ok || index<0 || index>=shared.size()) return false;
                    value=shared.at(index);
                } else if (kind=="b") {
                    if (value=="1") value="TRUE";
                    else if (value=="0") value="FALSE";
                }
                if (value.size()>32767 || (chars+=value.size())>8*1024*1024) return false;
                cells.append(value);
                inCell=false;
            } else if (xml.isEndElement() && xml.name()==u"row") {
                if (!inRow || inCell) return false;
                inRow=false;
                QStringList visible=cells;
                for (auto& cell:visible) cell.replace('\t',' ').replace('\r',' ').replace('\n',' ');
                const auto text=visible.join('\t');
                if (text.trimmed().isEmpty()) return true;
                if (result.passages.size()>=50000) return false;
                const auto begin=result.text.size();
                result.text+=text+'\n';
                result.passages.append(QVariantMap{{"ordinal",result.passages.size()},{"text",text},
                    {"anchorType","row"},{"sheet",name},{"row",row},{"cells",cells},{"pageNumber",-1},
                    {"charStart",begin},{"charEnd",begin+text.size()},{"timeStartMs",-1},
                    {"locator",name+QStringLiteral(" · Row %1").arg(row)}});
            }
            return true;
        })) return failure("Malformed or oversized XLSX worksheet. Check cell references and workbook size.");
    }
    if (result.passages.isEmpty()) return failure("No readable cell values in XLSX. Recalculate formulas before saving.");
    return result;
}
} // namespace WorkbookExtractor
