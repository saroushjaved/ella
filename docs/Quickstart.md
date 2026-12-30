# ELLA for Windows 11 x64

1. Download `ELLA-Setup.exe`. Check the SHA-256 against `SHA256SUMS.txt`. This build is unsigned and Windows may show a publisher warning. Run it as your usual Windows user. For the ZIP, extract the entire folder first and run `ELLA.exe`.
2. Choose **Add folder** for your documents. Use **Add Obsidian vault** for the vault root, the folder containing `.obsidian`. Add an existing `Documents\Ella Notes` directory as a normal folder if needed. Each folder starts private, including a vault inside another folder.
3. Press **Ctrl + Alt + Space** anywhere. Type a filename or words from the contents. Use quotes for a phrase. Arrow keys select a result. **Space** previews a selected row. **Ctrl + Space** previews while typing. **Enter** opens the original. **Esc** dismisses ELLA.
4. In Preview, compare the original scan with the recognized text. **Edit text** and **Save text** update only the local index. Review equations and handwriting carefully. Use **Settings → OCR → Thorough** for digital pen strokes on pages with typed text.
5. In **Settings → General** change the shortcut or enable sign-in startup. The tray icon reopens ELLA. Use **Quit ELLA** before updating or uninstalling.

## Connect an AI client

Open **Settings → MCP access**. Check only the folders the client may read. Copy the configuration for your client. The copy includes the real executable path and works from the extracted ZIP too. Merge it into the existing configuration, preserve other servers and restart the client.

- **Codex** uses `%USERPROFILE%\.codex\config.toml`.
- **Claude Desktop** uses `%APPDATA%\Claude\claude_desktop_config.json`.
- Other local stdio clients use the same command and arguments. In clients using a `servers` key, copy just the `ella` entry under that key.

Ask your assistant to list ELLA sources, search for a known phrase and cite its file and location. Keep the desktop app running for automatic updates. The local server can read the last index when the desktop is closed.

All connected clients see the same checked folders. A client may send retrieved content to its model provider. Unchecking blocks subsequent MCP reads. It cannot recall excerpts already returned.

## Troubleshooting

- Search recent files while OCR finishes. **Settings → Folders → View issues** lists unreadable files. Use **Refresh** or **F5** to check for changes. **Rescan all** also retries unchanged files.
- Obsidian must already know the vault. Default readers vary in support for opening at a page. Preview always uses the matching indexed location.
- ELLA keeps its local index, settings and corrections in `%LOCALAPPDATA%\ELLA Search`. Both distributions use this profile. Uninstalling the app preserves it. Removing an indexed folder in Settings deletes its saved corrections. A separately added nested folder remains excluded from the parent even after removal. Add it back separately to index it again.
- To uninstall, close connected clients, quit ELLA from the tray and use Windows **Settings → Apps → Installed apps → ELLA → Uninstall**. For the ZIP, disable startup first and delete the extracted app folder. Remove the client configuration if you no longer use it.
