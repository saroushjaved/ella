// Explicitly invoked Phase 12 scenario 1. Never register this executable with CTest.
#include "assistant/AssistantCoordinator.h"
#include "assistant/AssistantService.h"
#include "core/PersonalWorkspace.h"
#include "database/DatabaseManager.h"
#include <QCoreApplication>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QJsonDocument>
#include <QProcess>
#include <QSettings>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QTest>
#include <algorithm>
#include <cstdio>
#include <stdexcept>

namespace {
void logEvent(const QVariantMap &fields) {
    const auto line = QJsonDocument::fromVariant(fields).toJson(QJsonDocument::Compact);
    std::puts(line.constData());
    std::fflush(stdout);
}

void require(bool ok, const QString &description) {
    if (!ok) throw std::runtime_error(description.toStdString());
}

int runStage(const QString &stage, const QString &root) {
    const QDir dir(root);
    require(!root.isEmpty() && dir.exists(".local-qa") && dir.isAbsolute(), "Missing isolated profile");
    QStandardPaths::setTestModeEnabled(true);
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, root);
    QSettings::setPath(QSettings::IniFormat, QSettings::SystemScope, root);
    QCoreApplication::setOrganizationName("EllaLocalValidation");
    QCoreApplication::setApplicationName("PersonalAssistant");
    qputenv("ELLA_APP_DATA_DIR",root.toUtf8());
    qputenv("ELLA_ASSISTANT_MODE","managed");
    qputenv("ELLA_ASSISTANT_PYTHON",QDir(QCoreApplication::applicationDirPath())
              .absoluteFilePath("../engine/.venv/Scripts/python.exe").toUtf8());
    auto &db=DatabaseManager::instance();
    require(db.initialize(),db.lastError());
    if (stage=="prepare") return 0;

    PersonalWorkspace workspace;
    AssistantService service;
    AssistantCoordinator chat(&service);
    QObject::connect(&workspace,&PersonalWorkspace::projectChanged,&chat,&AssistantCoordinator::projectChanged);
    const auto config=service.configuration();
    require(config["mode"]=="managed" && config["model"]=="Qwen3.5-9B-Q4_K_M", "Expected managed Qwen");
    require(QTest::qWaitFor([&]{return service.available();},20000),service.statusMessage());
    logEvent({{"stage",stage},{"device",config["workerDevice"]},{"process",QCoreApplication::applicationPid()}});
    QSettings state;
    int misses=0;
    auto found=[&](const QString &id, bool archived) {
        const auto results=chat.searchChats("Study session",archived);
        return std::any_of(results.cbegin(),results.cend(),[&](const QVariant &entry) {
            return entry.toMap()["id"].toString()==id;
        });
    };
    auto check=[&](QString name, bool result) {
        logEvent({{"check",name},{"pass",result}});
        if (!result) ++misses;
    };
    auto ask=[&](QString name, QString prompt, int pairs, QString expectedMemory=QString()) {
        QElapsedTimer timer;
        timer.start();
        require(chat.submit(prompt,"auto"),"Submit failed: "+chat.status());
        require(QTest::qWaitFor([&]{return !chat.active();},155000),"Turn timeout");
        const auto msg=chat.messages().last().toMap();
        const auto context=msg.value("context").toMap();
        const auto answer=msg.value("content").toString();
        const auto inputs=context.value("inputs").toStringList();
        QStringList memories;
        for (const auto &input : inputs)
            if (input.startsWith("memory-")) memories << input;
        logEvent({{"turn",name},{"prompt",prompt},{"answer",answer},{"elapsedMs",timer.elapsed()},
                  {"status",msg.value("status")},{"provider",msg.value("provider")},{"model",msg.value("model")},
                  {"historyPairs",context.value("pairs")},{"external",msg.value("externalAttempt")},
                  {"memoryCount",memories.size()},{"profile",inputs.contains("local-preferences")},
                  {"inputBytes",context.value("inputBytes")},{"error",msg.value("errorCode")}});
        require(msg.value("status")=="completed" && msg.value("model")==config["model"]
            && msg.value("provider")=="local" && msg.contains("externalAttempt")
            && !msg.value("externalAttempt").toBool() && msg.value("intent")=="chat"
            && msg.value("citations").toList().isEmpty() && !answer.isEmpty(),
            "Expected completed local Qwen turn: "+service.statusMessage());
        check(name+" context", context.value("pairs").toInt()==pairs && inputs.contains("local-preferences")
             && (expectedMemory.isEmpty()?memories.isEmpty():memories==QStringList{expectedMemory}));
        return answer.trimmed().toLower();
    };
    const QString preference="My preferred notebook color is vermilion.";
    const QString question="I need a new notebook. Which color should I choose based on my saved preference? "
                           "Reply with only the color, or UNKNOWN if you have no preference for me.";
    if (stage=="start") {
        require(chat.conversations().isEmpty() && chat.memories().isEmpty(),"Expected empty profile");
        auto prefs=chat.preferences();
        prefs["displayName"]="Mira";
        prefs["length"]="short";
        prefs["tone"]="direct";
        prefs["route"]="local";
        prefs["units"]="metric";
        require(chat.savePreferences(prefs),"Save preferences");
        auto greeting=ask("greeting","Hello, ELLA. Greet me by my preferred name and suggest one way to focus in a single sentence.",0);
        check("personalized greeting",greeting.contains("mira"));
        auto first=ask("planning","My fictional study session is called Larkspur-47. I have 45 minutes. "
                       "Allow 12 minutes for reading and 8 for notes. How much time remains for practice?",1);
        check("time calculation",first.contains("25"));
        auto next=ask("follow-up","Change the notes portion to 13 minutes. What is the session called and how many minutes remain for practice?",2);
        check("same chat recall",next.contains("larkspur-47"));
        check("revised arithmetic",next.contains("20"));
        state.setValue("qa/previousAnswer",next);
        const auto original=chat.currentConversationId();
        require(chat.changeConversation(original,"Study session",false),"Rename chat");
        state.setValue("qa/conversation",original);
        chat.newConversation();
        require(chat.submit("Remember that "+preference,"auto") && chat.memories().isEmpty(),"Memory approval required");
        const auto pending=chat.memorySuggestions();
        require(pending.size()==1 && pending.first().toMap()["status"]=="pending","Missing proposal");
        chat.newConversation();
        check("pending memory withheld",ask("before approval",question,0).contains("unknown"));
        require(chat.reviewMemorySuggestion(pending.first().toMap()["id"].toString(),true),"Memory approval");
        require(chat.memories().size()==1,"Approved record missing");
        const auto id=chat.memories().first().toMap()["id"].toString();
        state.setValue("qa/memory",id);
        chat.newConversation();
        check("approved preference used",ask("after approval",question,0,id).contains("vermilion"));
        chat.openConversation(original);
        require(chat.currentConversationId()==original,"Switch conversation");
        state.sync();
    } else if (stage=="resume") {
        const auto original=state.value("qa/conversation").toString();
        const auto id=state.value("qa/memory").toString();
        require(!original.isEmpty() && !id.isEmpty(),"Missing validation state");
        check("persisted settings",chat.preferences()["displayName"]=="Mira" && chat.preferences()["units"]=="metric"
              && chat.preferences()["length"]=="short" && chat.preferences()["route"]=="local");
        check("last active chat and search",chat.currentConversationId()==original && chat.messages().size()==6
              && chat.searchChats("Study session",false).size()==1 && chat.searchChats("Larkspur-47",false).size()==1);
        require(chat.memories().size()==1 && chat.memories().first().toMap()["id"]==id,"Persistent memory missing");
        check("previous answer saved verbatim",chat.messages().last().toMap()["content"].toString().trimmed().toLower()
              ==state.value("qa/previousAnswer").toString());
        const auto resumed=ask("after restart","What was the name of our session, the revised time for notes, and the time left for practice?",3,id);
        check("post-restart recall",resumed.contains("larkspur-47") && resumed.contains("13"));
        check("post-restart arithmetic",resumed.contains("20"));
        const auto recheck=ask("recheck","Please double-check that calculation. Subtract reading first, then notes. "
                               "Show each subtraction and the final minutes for practice.",4,id);
        check("recheck correct",recheck.contains("33") && recheck.contains("20"));
        chat.newConversation();
        check("cross-chat memory after restart",ask("fresh chat",question,0,id).contains("vermilion"));
        const auto clean=ask("chat isolation","What was the exact name of the study session in this chat? Reply UNKNOWN if I have not mentioned it here.",1,id);
        check("previous conversation excluded",clean.contains("unknown") && !clean.contains("larkspur"));
        require(workspace.saveProject({{"name","Separate workspace"}}),"Create isolated workspace");
        const auto project=workspace.projects().last().toMap()["id"].toString();
        require(project!="personal" && workspace.selectProject(project),"Switch to separate workspace");
        require(chat.memories().isEmpty() && chat.conversations().isEmpty(),"Workspace isolation failed");
        check("personal record excluded from project",ask("separate project",question,0).contains("unknown"));
        require(workspace.selectProject("personal"),"Restore personal scope");
        require(chat.updateMemory(id,"My preferred notebook color is turquoise.","preference"),"Edit memory");
        chat.newConversation();
        const auto edited=ask("updated memory",question,0,id);
        check("new value replaces original",edited.contains("turquoise") && !edited.contains("vermilion"));
        require(chat.deleteMemory(id) && chat.memories().isEmpty(),"Delete memory");
        const auto sameChat=ask("old chat after deletion",question,1);
        check("deleted preference treated as unknown in existing chat",sameChat.contains("unknown"));
        chat.newConversation();
        check("deleted value withheld",ask("after deletion",question,0).contains("unknown"));
        require(chat.changeConversation(original,"Study session",true),"Archive chat");
        check("archived chat hidden",!found(original,false) && found(original,true));
    } else if (stage=="confirm") {
        require(chat.memories().isEmpty(),"Deletion did not persist");
        const auto original=state.value("qa/conversation").toString();
        check("archive persisted",!found(original,false) && found(original,true));
        chat.newConversation();
        const auto result=ask("deletion after restart",question,0);
        check("no stale preference",result.contains("unknown") && !result.contains("turquoise") && !result.contains("vermilion"));
        require(chat.changeConversation(state.value("qa/conversation").toString(),"Study session",false),"Restore chat");
        check("restored chat searchable",found(original,false) && !found(original,true));
        chat.newConversation();
        const auto arithmetic=ask("fresh calculation","Calculate 45 minus 12 minus 13. Reply with just the number.",0);
        check("standalone arithmetic",arithmetic=="20");
        chat.newConversation();
        const auto draft=ask("natural-language assistance","Write a friendly one-sentence reminder for me to pack a blue sketchbook "
                             "before my Friday workshop. Just write the reminder, do not schedule it.",0);
        check("draft includes constraints",draft.contains("friday") && draft.contains("blue") && draft.contains("sketchbook"));
        const auto changed=ask("revised draft","Move it to Monday and change the item to a red pencil. Give me the revised sentence only.",1);
        check("revision replaces original details",changed.contains("monday") && changed.contains("red")
              && changed.contains("pencil") && !changed.contains("friday") && !changed.contains("sketchbook"));
        check("no routine or task created",workspace.routines().isEmpty() && workspace.tasks().isEmpty());
    } else throw std::runtime_error("Unknown validation stage");
    return misses?2:0;
}
}

int main(int argc,char **argv) {
    QCoreApplication app(argc,argv);
    const auto args=app.arguments();
    if (args.size()<2 || args[1]!="--live-local-qwen") return 64;
    try {
        if (args.size()==4) return runStage(args[2],args[3]);
        require(args.size()==2,"Unexpected arguments");
        QTemporaryDir profile;
        require(profile.isValid(),"Could not allocate disposable profile");
        QFile marker(profile.filePath(".local-qa"));
        require(marker.open(QIODevice::NewOnly|QIODevice::WriteOnly),"Profile marker");
        marker.close();
        int result=0;
        for (const auto stage : {"prepare","start","resume","confirm"}) {
            QProcess child;
            child.setProcessChannelMode(QProcess::ForwardedChannels);
            auto env=QProcessEnvironment::systemEnvironment();
            for (const auto &key : env.keys()) {
                const auto name=key.toUpper();
                if (name.startsWith("ELLA_") || name.startsWith("LLAMA_") || name.startsWith("CODEX_")
                    || name.startsWith("OPENAI_")) env.remove(key);
            }
            child.setProcessEnvironment(env);
            child.start(app.applicationFilePath(),{"--live-local-qwen",stage,profile.path()});
            require(child.waitForStarted() && child.waitForFinished(-1) && child.exitStatus()==QProcess::NormalExit,
                    "Validation subprocess failed");
            if (child.exitCode()==2) result=2;
            else if (child.exitCode()!=0) return child.exitCode();
            if (QString(stage)=="prepare")
                require(QFile::copy(profile.filePath("ella.db"),profile.filePath("baseline.db")),"Backup empty library");
        }
        return result;
    } catch (const std::exception &error) {
        logEvent({{"failure",QString::fromUtf8(error.what())}});
        return 1;
    }
}
