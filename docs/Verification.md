# ELLA 1.0.0 verification

**30 December 2026 · Windows x64 release · unsigned**

The Windows installer and portable ZIP ran under Wine 10 on Debian x64. **Native Windows 11 has not been verified.** All documents were synthetic.

## Release checks

| Check | Observed result |
| --- | --- |
| Automated tests | 24 passed on Linux. Covered document formats, Unicode, malformed files, duplicate content, incremental edits, hidden files, recovery, permissions, Qt controls and MCP. |
| Installation | The release EXE completed its interactive setup wizard under Wine, created a Start menu shortcut and uninstall entry, then opened ELLA. The ZIP contained the same 1,717 application files, byte for byte. |
| Packaged runtime | Both distributions passed 22 checks each using their own Python, a system-only PATH and an empty profile. OCR worked on the first scan without downloading models. The Wine prefix used Microsoft's UCRT in place of Wine's incomplete math implementation. Windows 11 supplies this system component. |
| Navigation and restart | Enter opened a legacy ELLA note and an associated text file in Wine Notepad. Ctrl + Alt + Space returned to ELLA from Notepad. Space previewed the matching PDF page. A new shortcut and index survived quitting and a Wine boot cycle. Sign-in startup launched ELLA in the background. |
| MCP | The official Python MCP client 2.4.1 initialized the installed server, discovered and called all 9 tools. It received no documents until approval. Unchecking the vault blocked the next read in the same session. TOML and JSON examples parsed successfully. |
| Uninstallation | The program folder, Start menu shortcut, startup value and installed-app registry entry disappeared. The profile database and six fixture files retained their SHA-256 hashes. |

## Search speed

Each run executed 100 filename and content queries, opening a new read-only connection per query and returning up to 51 results. Times exclude the 38 ms typing delay and UI paint. These workloads differ and do not predict performance on a specific PC.

| Runtime | Synthetic Markdown files | Median | 95th percentile |
| --- | ---: | ---: | ---: |
| Linux source | 10,000 | 3.34 ms | 4.98 ms |
| Windows portable under Wine | 2,500 | 6.41 ms | 14.88 ms |

## OCR limits

On one printed line, four artificial pen-stroke samples and five handwriting-style font renderings, RapidOCR matched **9/10** and Tesseract 5.5 matched **6/10**, ignoring case and whitespace. In the last Linux run RapidOCR took 1.49 seconds on first use and 0.17–0.35 seconds per remaining small sample. Tesseract took 0.27–1.26 seconds per sample, including a fresh process for each. Full pages and dense notes can take longer.

RapidOCR read `FILTER` and `GAIN 24` but returned only `IR` for `V = IR`. Tesseract missed `2πf`. A mixed PDF yielded its typed heading and handwritten word on page 3. A manual correction remained searchable after rescanning, renaming and reopening. Both engines use Apache-2.0. RapidOCR won on this sample set and bundles its model files in the Python wheel. Tesseract would need a separate Windows binary and language data.

**Untested on real handwriting, native Windows 11, a live Obsidian installation, external PDF page jumps, Codex or Claude Desktop.** URI generation and PDF launch arguments were tested separately. No code-signing certificate was available. Windows may warn about an unknown publisher.
