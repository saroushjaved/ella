# ELLA development

Maintain a local Windows x64 search palette, document index, offline OCR, Obsidian integration and read-only stdio MCP server. Keep this five-feature scope.

- The desktop owns the SQLite profile. Use disposable ELLA_HOME directories in tests. Do not edit source documents, follow symlinks or junctions, or expose unapproved folders to MCP.
- Keep startup independent of OCR and internet access. Preserve corrections across rescans and restarts. Never include personal files, user profiles, model binaries, secrets or build outputs in Git.
- Use synthetic fixtures for testing. Test both positive results and permission failures. Follow README.md for installation, tests and packaging.
- Verify the packaged artifacts independently of the source checkout. Distinguish Linux, Wine and native Windows results in release notes.
