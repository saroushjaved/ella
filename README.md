# ELLA

ELLA is a local document finder for Windows 11 x64. Press **Ctrl + Alt + Space** from any application, type a phrase and open the matching file. The tray app and your AI clients use the same local SQLite index. Search and OCR work offline.

## Get started

Run **ELLA-Setup.exe** as your normal user or extract **ELLA-Portable.zip** and run **ELLA.exe**. The release includes Python, Qt, PDFium and CPU OCR. No accounts, developer tools or model downloads are required. For source builds see [Development](docs/Development.md).

1. Select **Add folder** for documents and **Add Obsidian vault** for a vault root. Existing ELLA notes normally live in `Documents\Ella Notes`.
2. Search by filename, content, headings, metadata or tags. Quoted text searches for a phrase. Unquoted terms use prefixes.
3. Use **↑ ↓** to navigate, **Space** on a selected row to preview, **Ctrl + Space** while typing, **Enter** to open and **Esc** to dismiss. **Ctrl + ,** opens Settings.
4. For scans, choose **Edit text** in Preview, compare the page and transcript, then save. Recognition of handwriting, symbols and equations is imperfect.
5. In **Settings → MCP access**, explicitly share the folders your clients may read. Copy the client configuration and restart the client.

[Installation and shortcuts](docs/Quickstart.md) · [MCP configurations](docs/MCP.md) · [Verification](docs/Verification.md)

## What gets indexed

| File | Searchable information and location |
| --- | --- |
| PDF | Embedded text, properties and optionally OCR, by page |
| DOCX | Paragraphs and tables in the main document, plus core properties |
| PPTX | Slide text in presentation order and core properties |
| Markdown, TXT and `.ellanote` | Text passages, headings, line numbers and supported frontmatter |
| PNG, JPEG, WebP, BMP, TIFF | Local OCR with a separate record per TIFF page |
| Obsidian vault | Markdown, headings, aliases, tags, wikilinks, backlinks and supported files in the vault, including embeds |

The Office readers handle modern Open XML files. Convert legacy `.doc` and `.ppt` files to DOCX or PPTX first. Images embedded inside Office archives are outside the OCR pipeline. Password-protected and damaged files may only be searchable by name. Preview uses the indexed page, slide or passage. External applications determine whether they can jump to a location. ELLA passes page numbers to recognized PDF handlers. Vault Markdown opens through Obsidian's URI handler.

## Local behavior

- The indexer runs at startup and on changes. A 45-second reconciliation check covers nested edits and missed notifications. File size, modification time and identity let unchanged files skip extraction. **Refresh** checks immediately. **Rescan all** reprocesses unchanged files too.
- A content hash collapses identical results. OCR edits apply to identical copies in the same folder source. A rename preserves corrections. Changing the file's bytes creates a new revision.
- Automatic OCR covers photos, image-only pages and mixed PDFs containing raster images. Thorough mode renders every PDF page and can also find digital ink. Review the transcript before relying on values.
- Choose local folders. ELLA skips hidden/system entries, junctions, symlinks, hard-linked files, temporary Office files and its own index. A separately selected child folder stays independent of the parent's sharing settings.
- The per-user profile at `%LOCALAPPDATA%\ELLA Search` contains the index text, file paths, settings and corrections. It is ordinary local data, accessible to programs with your account permissions. Use Windows device protection as appropriate. The uninstaller preserves this profile. Removing a source deletes its index records and corrections.
- ELLA does not upload documents. A connected MCP client may forward tool output to its provider. Review approvals in Settings. Revoking access blocks future requests, including those in an open session.

## Development and licensing

See [Development](docs/Development.md) for tests and packaging. ELLA is distributed under [Apache-2.0](LICENSE). Bundled software and OCR weights have their own [license notices](packaging/licenses/NOTICE.txt).
