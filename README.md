# ELLA

ELLA is a local-first personal assistant and research workspace for Windows. Chat with Qwen, ask questions about your own documents, and turn cited findings into notes or drafts.

![Botanical Dusk Home with the animated orb and question box](docs/screenshots/home.png)

## Current Windows implementation

The [implementation report](docs/implementation-report.md) covers the offline development build, its limits and the repeatable Windows checks. [Implementation status](docs/implementation-status.md) and [session handoff](docs/SESSION_HANDOFF.md) track the master directive. Phase 12 covers [personal assistance](docs/phase-12-local-qwen.md) and [Scenarios 2–8](docs/phase-12-scenarios-2-8.md), including failures and blocked execution. Keep live providers, accounts, conductor work and real projects out of offline checks.

## Explore ELLA

- **Home** is a place to ask ELLA, search the library, or reopen a recent chat. The animated orb follows the Reduce motion setting.
- **Assistant** supports everyday chat without indexed documents. Choose **Library** for source-backed answers, or **Auto** to let ELLA choose. Citations link to the original passage. Conversations persist across restarts, and memory suggestions require review before ELLA uses them.
- **Library** indexes local folders and supports search, previews, annotations, collections, favorites, and source-linked Markdown notes.
- **Workspace** stores the active project, linked sources, tasks, decisions, artifacts and reports. Each named project has its own chats and approved memories. Use the task menu to review a LocalForge import. Draft creation, planning and running are separate decisions.
- **Routines** schedules local notices while the application is open. Missed slots are coalesced on restart.
- **File tools** previews file changes and new documents. **Connections** offers local drafts and read-only searches with destination-specific review.
- **Settings** includes appearance, provider setup, assistant preferences, memory review, and backup and restore.

| Assistant | Library |
| --- | --- |
| ![Assistant conversation with a citation](docs/screenshots/assistant.png) | ![Library grid with sample documents](docs/screenshots/library.png) |

| Workspace | Settings |
| --- | --- |
| ![Workspace board with three task columns](docs/screenshots/workspace.png) | ![Appearance settings with theme and motion controls](docs/screenshots/settings.png) |

Screenshots were captured in the Windows app using fictional conversations, documents, and tasks.

## Assistant providers

- **Local** runs managed Qwen or uses a configured loopback endpoint. It can work offline after setup. A local failure stays local.
- **Hybrid** is opt-in through the signed-in Codex CLI. Astra can receive an eligible standalone question and a draft for planning and review. Library passages, saved memories, previous chat messages, and preferences stay local. ELLA labels local fallback after Hybrid failure.
- **Direct cloud** is optional and limited to eligible standalone Chat. Windows protects its stored credential.

## Build on Windows

Use Qt 6.11.1 with MinGW 13.1 x64, CMake, and Python 3.12 with uv. From the repository root, with the Qt toolchain on your PATH:

~~~powershell
./scripts/check.ps1 -Component All
~~~

The development executable is `build-dev\appSecondBrain.exe`. Use the isolated [offline verification steps](docs/implementation-report.md#windows-setup-and-reproducibility) while live validation is deferred. See the [Windows developer setup](docs/developer-setup-windows.md) for prerequisites and deployment.

### After separate live authorization

To install managed Qwen, run the setup script and select **Local model** under **Settings → AI & Models**. The optional artifacts are stored under `tools/local-ai/`.

~~~powershell
./scripts/setup-local-qwen.ps1
./scripts/setup-local-qwen.ps1 -VerifyOnly
~~~

Try **“Hi, ELLA”** from Home. Add a source and select **Library** in Assistant for a cited answer. Use **Settings → Assistant preferences** to adjust tone and review memory.

## Development

The C++/Qt/QML desktop app owns the library, citation validation, and chat storage. The Python package under `engine/` contains LocalForge, with its own CLI, MCP server, orchestration, and offline tests. Workspace simulation exercises the interface without running a real project. Real execution connects to an existing authenticated LocalForge project and requires explicit authorization.

- [Architecture](docs/architecture.md)
- [Roadmap](docs/roadmap.md)
- [Phase 1 implementation brief](docs/phase-1-intelligence-sol.md)
- [Development progress and verification](progress.md)
- [Engine documentation](engine/docs)

ELLA is licensed under Apache 2.0. Dependencies and optional models retain their respective licenses. [Third-party notices](docs/THIRD-PARTY-NOTICES.md)
