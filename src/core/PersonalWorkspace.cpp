#include "PersonalWorkspace.h"
#include "AppConfig.h"
#include "database/DatabaseManager.h"
#include <QDir>
#include <QJsonDocument>
#include <QSettings>
#include <QSqlError>
#include <QSqlQuery>
#include <QSqlRecord>
#include <QTimer>
#include <QUuid>

namespace {
QString uid() { return QUuid::createUuid().toString(QUuid::WithoutBraces); }
bool validDate(const QString &s) {
    return s.isEmpty() || (s.size() == 10 && QDate::fromString(s, Qt::ISODate).toString(Qt::ISODate) == s);
}
QString field(const QVariantMap &map, const QString &key) {
    const auto text = map.value(key).toString().trimmed();
    return text.isEmpty() ? QStringLiteral("") : text;
}
QVariant reference(const QString &id) { return id.isEmpty() ? QVariant() : QVariant(id); }
}

PersonalWorkspace::PersonalWorkspace(QObject *parent)
    : QObject(parent), db(DatabaseManager::instance().database())
{
    importBoard();
    auto *timer = new QTimer(this);
    connect(timer, &QTimer::timeout, this, [this] { checkDue(); });
    timer->start(60000);
    checkDue();
}

QVariantList PersonalWorkspace::rows(const QString &sql, const QVariantList &args) const
{
    QSqlQuery q(db);
    q.prepare(sql);
    for (const auto &arg : args) q.addBindValue(arg);
    QVariantList result;
    if (!q.exec()) {
        qWarning() << "Workspace query failed" << q.lastError().nativeErrorCode();
        return result;
    }
    const auto record = q.record();
    while (q.next()) {
        QVariantMap row;
        for (int i = 0; i < record.count(); ++i) row[record.fieldName(i)] = q.value(i);
        result << row;
    }
    return result;
}

bool PersonalWorkspace::write(const QString &sql, const QVariantList &args)
{
    QSqlQuery q(db);
    q.prepare(sql);
    for (const auto &arg : args) q.addBindValue(arg);
    return q.exec() && q.numRowsAffected() > 0;
}

bool PersonalWorkspace::begin()
{
    m_error.clear();
    return db.transaction() || reject("The library is busy. Try again.");
}

bool PersonalWorkspace::finish(bool ok, const QString &error)
{
    if (!ok || !db.commit()) {
        db.rollback();
        return reject(error.isEmpty() ? "The workspace change could not be saved." : error);
    }
    emit changed();
    return true;
}

bool PersonalWorkspace::reject(const QString &message)
{
    m_error = message;
    emit changed();
    return false;
}

bool PersonalWorkspace::importBoard()
{
    if (rows("SELECT 1 FROM workspace_state WHERE board_imported=0").isEmpty()) return true;
    QSettings legacy(QDir(AppConfig::appDataDirectory()).filePath("workspace-board.ini"), QSettings::IniFormat);
    const auto data = QJsonDocument::fromJson(legacy.value("WorkspaceBoard/tasksJson", "[]").toByteArray());
    if (legacy.status() != QSettings::NoError || !data.isArray())
        return reject("Could not read the previous task board. The original file was preserved.");
    if (!begin()) return false;
    for (const auto &raw : data.toVariant().toList()) {
        const auto task = raw.toMap();
        if (field(task,"title").isEmpty() ||
            !write("INSERT INTO personal_tasks(id,project_id,title,status) VALUES(?,'personal',?,?)",
                   {uid(),field(task,"title"),field(task,"status")}))
            return finish(false, "Task import failed. The previous board has been preserved.");
    }
    return finish(write("UPDATE workspace_state SET board_imported=1"));
}

QVariantList PersonalWorkspace::projects() const {
    return rows("SELECT * FROM projects ORDER BY archived, id!='personal', name");
}
QVariantMap PersonalWorkspace::current() const {
    return rows("SELECT p.* FROM projects p JOIN workspace_state s ON s.project_id=p.id").value(0).toMap();
}
QString PersonalWorkspace::scope() const { return current().value("id").toString(); }

bool PersonalWorkspace::saveProject(const QVariantMap &data)
{
    const auto name = field(data,"name"), directory = field(data,"directory"), deadline = field(data,"deadline");
    const auto forge = field(data,"forge_id"), id = field(data,"id");
    if (name.isEmpty() || name.size()>100 || field(data,"objective").size()>2000 ||
        field(data,"description").size()>2000 || !validDate(deadline) || (!forge.isEmpty() && QUuid(forge).isNull()))
        return reject("Check the name, description, objective, date and optional LocalForge UUID.");
    if (!directory.isEmpty() && (!QDir::isAbsolutePath(directory) || !QDir(directory).exists()))
        return reject("Choose an existing absolute project directory.");
    if (!id.isEmpty() && (id!=scope() || id=="personal")) return reject("Select an editable project.");
    if (!begin()) return false;
    return finish(write(R"(INSERT INTO projects(id,name,directory,description,objective,deadline,forge_id)
        VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,directory=excluded.directory,
        description=excluded.description,objective=excluded.objective,deadline=excluded.deadline,forge_id=excluded.forge_id)",
        {id.isEmpty()?uid():id,name,directory,field(data,"description"),field(data,"objective"),deadline,forge}),
        "Use a unique project name and check that the library is writable.");
}

bool PersonalWorkspace::selectProject(const QString &id)
{
    if (id==scope()) return true;
    if (!begin()) return false;
    if (!finish(write(R"(UPDATE workspace_state SET project_id=? WHERE EXISTS
            (SELECT 1 FROM projects WHERE id=? AND archived=0)
            AND NOT EXISTS(SELECT 1 FROM assistant_messages WHERE status IN ('pending','streaming')))",{id,id}),
            "Finish the active answer and choose a non-archived project.")) return false;
    emit projectChanged();
    return true;
}

bool PersonalWorkspace::archive(const QString &id, bool archived)
{
    if (id=="personal" || id==scope()) return reject("Switch to another project before archiving this one.");
    if (!begin()) return false;
    return finish(write("UPDATE projects SET archived=? WHERE id=?", {archived,id}));
}

bool PersonalWorkspace::record(const QString &kind, const QString &body)
{
    if (!QStringList{"Decision","Milestone","Artifact"}.contains(kind) || body.trimmed().isEmpty() || body.size()>2000)
        return reject("Enter a decision, milestone or artifact reference up to 2,000 characters.");
    if (!begin()) return false;
    return finish(write("INSERT INTO project_entries(project_id,kind,body) VALUES(?,?,?)",{scope(),kind,body.trimmed()}));
}

QVariantList PersonalWorkspace::findDocuments(const QString &term) const
{
    return rows("SELECT id,name,path FROM files WHERE removed_at IS NULL AND instr(lower(name),lower(?))>0 ORDER BY name LIMIT 100",{term});
}

bool PersonalWorkspace::linkDocument(int id, bool link)
{
    if (scope()=="personal") return reject("Choose a named project to link sources.");
    if (!begin()) return false;
    return finish(write(link ? "INSERT INTO project_files SELECT ?,id FROM files WHERE id=? AND removed_at IS NULL"
                             : "DELETE FROM project_files WHERE project_id=? AND file_id=?", {scope(),id}),
                  "This source is unavailable or already linked.");
}

QVariantList PersonalWorkspace::documents() const {
    return searchSources("");
}

QVariantList PersonalWorkspace::searchSources(const QString &term) const {
    return rows(R"(SELECT id,name,path FROM scoped_files WHERE instr(lower(name),lower(?))>0
        ORDER BY indexed_at DESC, id DESC LIMIT 200)",{term.trimmed()});
}

QVariantList PersonalWorkspace::tasks() const {
    return rows(R"(SELECT * FROM personal_tasks WHERE project_id=? AND removed=0
        ORDER BY status='done', deadline='', deadline, priority, updated DESC, id)", {scope()});
}
QVariantList PersonalWorkspace::history(const QString &id) const {
    return rows(R"(SELECT e.event,e.occurred FROM task_events e JOIN personal_tasks t ON t.id=e.task_id
        WHERE t.id=? AND t.project_id=? ORDER BY e.id DESC LIMIT 100)",{id,scope()});
}


bool PersonalWorkspace::savePlan(const QString &expectedProject, const QStringList &steps)
{
    if (steps.isEmpty() || steps.size()>20 || expectedProject!=scope())
        return reject("Review one to twenty steps for the current project.");
    if (!begin()) return false;
    QString previous;
    for (const auto &step : steps) {
        const auto title=step.simplified();
        if (title.isEmpty() || title.size()>512)
            return finish(false,"Each step needs a title up to 512 characters.");
        const auto id=uid();
        if (!write("INSERT INTO personal_tasks(id,project_id,title,status,dependency) VALUES(?,?,?,'todo',?)",
                   {id,expectedProject,title,reference(previous)}) ||
            !write("INSERT INTO task_events(task_id,event) VALUES(?,'Created from reviewed plan')",{id}))
            return finish(false);
        previous=id;
    }
    return finish(true);
}

bool PersonalWorkspace::saveTask(const QVariantMap &data)
{
    auto id = field(data,"id");
    const auto title = field(data,"title"), deadline = field(data,"deadline");
    const auto parent = field(data,"parent"), dependency = field(data,"dependency");
    const auto priority = data.value("priority",2).toInt(), recurrence = data.value("recurrence",0).toInt();
    const bool remind = data.value("remind").toBool();
    if (title.isEmpty() || title.size()>512 || priority<1 || priority>3 || recurrence<0 || recurrence>365 ||
        !validDate(deadline) || ((remind || recurrence) && deadline.isEmpty()) || field(data,"criteria").size()>1500)
        return reject("Check task length, priority, recurrence and date. Reminders and recurring tasks need a due date.");
    const bool create = id.isEmpty();
    if (create) id = uid();
    if (!begin()) return false;
    const auto project = scope();
    // Directed prerequisite edges include implicit subtask completion.
    if (!create && rows("SELECT 1 FROM personal_tasks WHERE id=? AND project_id=? AND removed=0",{id,project}).isEmpty())
        return finish(false, "Select a task in this project.");
    for (const auto &other : {parent,dependency}) {
        if (other.isEmpty()) continue;
        if (other==id || rows("SELECT 1 FROM personal_tasks WHERE id=? AND project_id=? AND removed=0",{other,project}).isEmpty())
            return finish(false,"A task cannot refer to itself or a different project.");
    }
    if (!write(R"(INSERT INTO personal_tasks(id,project_id,title,status,priority,deadline,parent,dependency,criteria,recurrence,remind)
            VALUES(?,?,?,'todo',?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,priority=excluded.priority,
            deadline=excluded.deadline,parent=excluded.parent,dependency=excluded.dependency,criteria=excluded.criteria,
            recurrence=excluded.recurrence,remind=excluded.remind,updated=CURRENT_TIMESTAMP)",
            {id,project,title,priority,deadline,reference(parent),reference(dependency),field(data,"criteria"),recurrence,remind}))
        return finish(false);
    QSqlQuery check(db);
    check.prepare(R"(WITH RECURSIVE edge(a,b) AS (
        SELECT id,dependency FROM personal_tasks WHERE project_id=? AND removed=0 AND dependency IS NOT NULL
        UNION SELECT parent,id FROM personal_tasks WHERE project_id=? AND removed=0 AND parent IS NOT NULL),
        required(t) AS (SELECT b FROM edge WHERE a=? UNION SELECT b FROM edge JOIN required ON a=t)
        SELECT EXISTS(SELECT 1 FROM required WHERE t=?) OR EXISTS(
          SELECT 1 FROM edge JOIN personal_tasks x ON a=x.id JOIN personal_tasks y ON b=y.id
          WHERE x.status='done' AND y.status!='done'))");
    for (const auto &v : {project,project,id,id}) check.addBindValue(v);
    if (!check.exec() || !check.next() || check.value(0).toBool())
        return finish(false, "This creates a dependency loop or blocks a completed task.");
    check.finish();
    return finish(write("INSERT INTO task_events(task_id,event) VALUES(?,?)",{id,create?"Created":"Edited"}));
}

bool PersonalWorkspace::moveTask(const QString &id, const QString &status)
{
    if (!QStringList{"todo","doing","done","remove"}.contains(status)) return reject("Unknown task state.");
    if (!begin()) return false;
    const auto task = rows("SELECT * FROM personal_tasks WHERE id=? AND project_id=? AND removed=0",{id,scope()}).value(0).toMap();
    if (task.isEmpty() || task.value("status")==status) return finish(false, "This task is unavailable or already in that state.");
    if ((status=="doing" || status=="done") && !rows(
            "SELECT 1 FROM personal_tasks WHERE id=? AND status!='done'",{task.value("dependency")}).isEmpty())
        return finish(false,"Complete the prerequisite task first.");
    if (status=="done" && !rows("SELECT 1 FROM personal_tasks WHERE parent=? AND removed=0 AND status!='done'",{id}).isEmpty())
        return finish(false,"Complete all subtasks first.");
    if (status=="remove" && !rows("SELECT 1 FROM personal_tasks WHERE removed=0 AND (parent=? OR dependency=?)",{id,id}).isEmpty())
        return finish(false,"Remove dependent links first.");
    if (task.value("status")=="done" && status!="remove" && !rows(
        "SELECT 1 FROM personal_tasks WHERE removed=0 AND status='done' AND (dependency=? OR id=?)",{id,task.value("parent")}).isEmpty())
        return finish(false,"Reopen the dependent or parent task first.");
    if (!(status=="remove" ? write("UPDATE personal_tasks SET removed=1 WHERE id=?",{id})
                            : write("UPDATE personal_tasks SET status=?,updated=CURRENT_TIMESTAMP WHERE id=?",{status,id})))
        return finish(false);
    const int days = task.value("recurrence").toInt();
    if (status=="done" && days>0) {
        auto due = QDate::fromString(task.value("deadline").toString(),Qt::ISODate);
        const auto delta = qMax<qint64>(0,due.daysTo(QDate::currentDate()));
        due = due.addDays((delta / days + 1) * days);
        const auto next = uid();
        if (!due.isValid() || due.year()>9999 || !write(R"(INSERT INTO personal_tasks(id,project_id,title,status,priority,deadline,criteria,recurrence,remind)
                SELECT ?,project_id,title,'todo',priority,?,criteria,recurrence,remind FROM personal_tasks WHERE id=?)",
                {next,due.toString(Qt::ISODate),id}) ||
            !write("UPDATE personal_tasks SET recurrence=0 WHERE id=?",{id}) ||
            !write("INSERT INTO task_events(task_id,event) VALUES(?,'Recurring occurrence')",{next}))
            return finish(false);
    }
    return finish(write("INSERT INTO task_events(task_id,event) VALUES(?,?)",{id,status}));
}

QString PersonalWorkspace::summary(const QString &project, const QString &kind, QDate today) const
{
    const auto header = rows("SELECT * FROM projects WHERE id=?",{project}).value(0).toMap();
    QStringList lines{header.value("name").toString()+" · "+kind+" · "+today.toString(Qt::ISODate)};
    for (const auto &key : {"description","objective","deadline"})
        if (!field(header,key).isEmpty()) lines << field(header,key);
    const auto counts = rows("SELECT count(*) AS total,count(CASE WHEN status='done' THEN 1 END) AS done FROM personal_tasks WHERE project_id=? AND removed=0",{project}).value(0).toMap();
    lines << QString("%1 of %2 tasks complete").arg(counts["done"].toInt()).arg(counts["total"].toInt());
    if (kind=="Research monitoring") {
        for (const auto &item : rows(R"(SELECT DISTINCT f.name,f.indexed_at FROM files f LEFT JOIN project_files pf ON f.id=pf.file_id
            WHERE f.removed_at IS NULL AND (pf.project_id=? OR (?='personal' AND pf.project_id IS NULL))
            ORDER BY f.indexed_at DESC LIMIT 10)",{project,project})) {
            const auto doc = item.toMap();
            lines << doc["name"].toString()+" · "+doc["indexed_at"].toString();
        }
    } else if (kind=="Commitments") {
        for (const auto &item : rows("SELECT memory_text FROM assistant_memories WHERE project_id=? AND category='commitment' AND deleted_at IS NULL AND (expires='' OR expires>?) ORDER BY updated_at DESC LIMIT 20",{project,today.toString(Qt::ISODate)}))
            lines << item.toMap()["memory_text"].toString();
    } else {
        const bool review = kind=="Weekly review" || kind=="End of day";
        const auto date=today.toString(Qt::ISODate);
        const bool daily=kind=="Daily plan", briefing=kind=="Morning briefing";
        auto tasks=rows(R"(SELECT t.title,t.status,t.deadline,t.priority,d.title AS blocked_by
            FROM personal_tasks t LEFT JOIN personal_tasks d ON t.dependency=d.id AND d.status!='done'
            WHERE t.project_id=? AND t.removed=0 AND (t.status!='done' OR (? AND date(t.updated,'localtime')>=?))
            AND (?=0 OR (t.deadline!='' AND t.deadline<=?))
            AND (?=0 OR (t.deadline!='' AND t.deadline<=?) OR t.priority=1 OR t.status='doing')
            ORDER BY (t.deadline!='' AND t.deadline<=?) DESC, t.status='doing' DESC,
                t.deadline='',t.deadline,t.priority,t.id LIMIT ?)",
            {project,review,today.addDays(kind=="Weekly review"?-6:0).toString(Qt::ISODate),
             int(kind=="Deadline watch"),today.addDays(7).toString(Qt::ISODate),int(daily),date,date,briefing?5:50});
        if (briefing) lines << "Up next · up to five open tasks";
        if (daily) lines << "Due, in progress and high priority";
        if (kind=="Deadline watch") lines << "Overdue and next seven days";
        for (const auto &item : tasks) {
            const auto task = item.toMap();
            const auto due = field(task,"deadline");
            const auto blocked = field(task,"blocked_by");
            const QString state=field(task,"status")=="done" ? "done" :
                !blocked.isEmpty() ? "waiting on "+blocked : field(task,"status");
            const auto timing=due.isEmpty() ? QString() : " · "+(state!="done" && due<date?"overdue ":QString())+due;
            lines << "• "+field(task,"title")+" · "+state+timing;
        }
        for (const auto &item : rows("SELECT kind,body FROM project_entries WHERE project_id=? ORDER BY id DESC LIMIT 20",{project}))
            lines << item.toMap()["kind"].toString()+" · "+item.toMap()["body"].toString();
    }
    return lines.join('\n').left(12000);
}

QString PersonalWorkspace::report() const { return summary(scope(),"Project status",QDate::currentDate()); }
QVariantList PersonalWorkspace::notices() const {
    return rows("SELECT * FROM notices WHERE project_id=? ORDER BY seen,id DESC LIMIT 100",{scope()});
}
QVariantList PersonalWorkspace::routines() const {
    return rows("SELECT kind,substr(due,1,10) AS due,coalesce(nullif(substr(due,12,5),''),'00:00') AS localTime,interval,remaining FROM routines WHERE project_id=? ORDER BY routines.due,kind",{scope()});
}
bool PersonalWorkspace::dismiss(int id) {
    if (!begin()) return false;
    return finish(write("UPDATE notices SET seen=1 WHERE id=? AND project_id=?",{id,scope()}));
}

bool PersonalWorkspace::schedule(const QString &kind, const QString &start, int interval, int limit, const QString &localTime)
{
    if (!QStringList{"Morning briefing","Daily plan","Weekly review","Deadline watch","Project status",
                     "Research monitoring","Commitments","End of day"}.contains(kind) ||
        localTime.size()!=5 || !QTime::fromString(localTime,"HH:mm").isValid() || !validDate(start) || start.isEmpty() || interval<1 || interval>365 || limit<0 || limit>365)
        return reject("Choose a routine, date, local time (HH:mm) and interval between 1 and 365 days, with up to 365 runs.");
    if (!begin()) return false;
    return finish(write(R"(INSERT INTO routines VALUES(?,?,?,?,?) ON CONFLICT(project_id,kind)
        DO UPDATE SET due=excluded.due,interval=excluded.interval,remaining=excluded.remaining)",
        {scope(),kind,start+"T"+localTime,interval,limit}) && write("INSERT INTO project_entries(project_id,kind,body) VALUES(?,?,?)",
        {scope(),limit?"Routine enabled":"Routine cancelled",kind}));
}

bool PersonalWorkspace::checkDue(QDate today, QTime localTime)
{
    // Only local notifications. Coalesce missed runs and atomically advance each cursor.
    const auto date = today.toString(Qt::ISODate);
    if (!today.isValid() || !localTime.isValid() || !db.transaction()) return false;
    QSqlQuery insert(db);
    insert.prepare(R"(INSERT OR IGNORE INTO notices(project_id,source,due,body)
        SELECT project_id,t.id,t.deadline,'Due '||t.deadline||' · '||title FROM personal_tasks t JOIN projects p ON t.project_id=p.id
        WHERE archived=0 AND removed=0 AND status!='done' AND remind=1 AND t.deadline<>'' AND t.deadline<=?)");
    insert.addBindValue(date);
    if (!insert.exec()) return finish(false);
    bool didChange = insert.numRowsAffected()>0;
    for (const auto &raw : rows(R"(SELECT r.* FROM routines r JOIN projects p ON r.project_id=p.id WHERE archived=0
        AND remaining>0 AND due<=? ORDER BY due LIMIT 16)",{date+"T"+localTime.toString("HH:mm")})) {
        const auto job=raw.toMap();
        const auto project=field(job,"project_id"), kind=field(job,"kind");
        const auto scheduled=field(job,"due");
        const auto due=QDate::fromString(scheduled.left(10),Qt::ISODate);
        const auto time=scheduled.size()==16 ? scheduled.mid(11) : QStringLiteral("00:00");
        const int step=job.value("interval").toInt();
        if (!due.isValid() || step<=0) return finish(false);
        // Coalesce old slots while retaining a later slot on the same day.
        const auto elapsed=due.daysTo(today);
        const bool laterToday=(elapsed%step==0 && time>localTime.toString("HH:mm"));
        const auto next=laterToday ? today : due.addDays((elapsed/step+1)*step);
        const auto occurrence=next.addDays(-step).toString(Qt::ISODate)+"T"+time;
        if (!next.isValid() || next.year()>9999) return finish(false,"The schedule exceeds the supported date range.");
        if (!write(R"(INSERT INTO notices(project_id,source,due,body) VALUES(?,?,?,?)
               ON CONFLICT(project_id,source,due) DO UPDATE SET body=excluded.body,seen=0)",
                   {project,kind,occurrence,summary(project,kind,today)}) ||
            !write("UPDATE routines SET due=?,remaining=remaining-1 WHERE project_id=? AND kind=?",{next.toString(Qt::ISODate)+"T"+time,project,kind}))
            return finish(false);
        didChange=true;
    }
    if (!didChange) { db.rollback(); return true; }
    return finish(true);
}
