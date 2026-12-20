#pragma once

#include <QByteArray>
#include <QString>

// Plain text revisions always produce a new document. No document macro,
// hyperlink, embedded resource, or external converter is invoked.
namespace ProductivityDocuments {
bool supports(const QString& extension);
QByteArray render(const QString& extension, const QString& content, QString* error);
QString extract(const QString& path, QString* error);
}
