#pragma once

#include <QHash>
#include <QString>

// Index visible text without rendering a document, following links, loading
// fonts/images, running scripts or requiring a GUI application on the worker.
namespace HtmlExtractor {
inline QString entity(QStringView name) {
    static const QHash<QString,QString> names{
        {"amp","&"},{"lt","<"},{"gt",">"},{"nbsp"," "},{"quot","\""},{"apos","'"},
        {"ndash","–"},{"mdash","—"},{"hellip","…"},{"le","≤"},{"ge","≥"},{"times","×"},
        {"deg","°"},{"copy","©"},{"micro","µ"},{"lsquo","‘"},{"rsquo","’"},
        {"ldquo","“"},{"rdquo","”"},{"minus","−"},{"plusmn","±"}
    };
    if (name.startsWith(u'#')) {
        const bool hex=name.startsWith(u"#x",Qt::CaseInsensitive);
        bool ok=false;
        const char32_t code=name.mid(hex ? 2 : 1).toUInt(&ok,hex ? 16 : 10);
        if (ok && code>=32 && code<=0x10ffff && !(code>=0xd800 && code<=0xdfff))
            return QString::fromUcs4(&code,1);
    }
    return names.value(name.toString());
}

inline QString visibleText(QStringView input) {
    static const QStringList skipped{"head","script","style","template","noscript","svg","iframe"};
    static const QStringList breaks{"br","p","hr","li","section","article","div","tr","pre","h1","h2","h3","h4","h5","h6"};
    QString output;
    output.reserve(input.size());
    bool space=false;
    for (qsizetype i=0;i<input.size();) {
        if (input.at(i)=='<' && i+1<input.size() &&
                (input.at(i+1).isLetter() || QStringView(u"/!?").contains(input.at(i+1)))) {
            if (input.mid(i,4)==u"<!--") {
                const auto end=input.indexOf(u"-->",i+4);
                if (end<0) break;
                i=end+3;
                continue;
            }
            ++i;
            const bool closing=input.at(i)=='/';
            if (closing) ++i;
            const auto start=i;
            while (i<input.size() && input.at(i).isLetterOrNumber()) ++i;
            const auto tag=input.mid(start,i-start).toString().toLower();
            QChar quote;
            while (i<input.size()) {
                const auto c=input.at(i++);
                if (!quote.isNull()) { if (quote==c) quote=QChar(); }
                else if (c=='\'' || c=='"') quote=c;
                else if (c=='>') break;
            }
            if (!closing && skipped.contains(tag)) {
                const auto end=input.indexOf(QStringLiteral("</")+tag,i,Qt::CaseInsensitive);
                if (end<0) break;
                i=end;
            }
            if (breaks.contains(tag) && !output.isEmpty() && output.back()!='\n') {
                output+='\n'; space=false;
            } else if (tag=="td" || tag=="th") space=true;
            continue;
        }
        auto c=input.at(i++);
        if (c.isSpace()) { space=true;continue; }
        if (space && !output.isEmpty() && output.back()!='\n') output+=' ';
        space=false;
        if (c=='&') {
            const auto length=input.mid(i,16).indexOf(u';');
            if (length>0) {
                const auto value=entity(input.mid(i,length));
                if (!value.isEmpty()) { output+=value; i+=length+1; continue; }
            }
        }
        output+=c;
    }
    return output.trimmed();
}
} // namespace HtmlExtractor
