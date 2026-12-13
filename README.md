# ELLA

ELLA is a local-first personal assistant and research workspace for Windows. Chat with Qwen, ask questions about your own documents, and turn cited findings into notes or drafts.

![Botanical Dusk Home with the animated orb and question box](docs/screenshots/home.png)

## Explore ELLA

- **Home** is a place to ask ELLA, search the library, or reopen a recent chat. The animated orb follows the Reduce motion setting.
- **Assistant** supports everyday chat without indexed documents. Choose **Library** for source-backed answers, or **Auto** to let ELLA choose. Citations link to the original passage. Conversations persist across restarts, and memory suggestions require review before ELLA uses them.
- **Library** indexes local folders and supports search, previews, annotations, collections, favorites, and source-linked Markdown notes.
- **Workspace** has a task board and a separate run dialog for LocalForge. An assistant draft can prefill the review. Running a project still requires confirmation against its current version.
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

Run `build-dev\appSecondBrain.exe`. See the [Windows developer setup](docs/developer-setup-windows.md) for prerequisites and deployment.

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
