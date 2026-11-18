# Kotanizer v1.0.0 — Windows

Local-first document organizer, converter and study-book compiler. Documents never leave your machine.

## Downloads

| File | Size | Notes |
| --- | --- | --- |
| `Kotanizer-Setup.exe` | 341.8 MB | Installer (per-user install, Inno Setup) |
| `Kotanizer-Windows-x64.zip` | 364 MB | Portable: extract and run `Kotanizer.exe` |

Both bundles ship the bundled Model2Vec embedding model, so semantic search, clustering and Kitaplık work offline out of the box.

## SHA-256

```
095640c815476d6cf7c4a5236caf0e5775045974dcea1606df3e28ff5b90ce84  Kotanizer-Setup.exe
1949ca35b9f7814c66948deeecb6e4ecc67c47d71b1025c94e0ecbe0bf8b6e0d  Kotanizer-Windows-x64.zip
```

Verify with PowerShell:

```powershell
Get-FileHash .\Kotanizer-Setup.exe -Algorithm SHA256
```

## ⚠️ The installer is not code-signed

Windows SmartScreen will show "Windows protected your PC" on first run, and some antivirus engines may flag PyInstaller bundles as false positives.

To proceed: **More info → Run anyway**. The SHA-256 values above let you confirm the download was not modified. Code signing may be added in a future release.

## Requirements

- Windows 10/11, 64-bit
- Microsoft Word is optional (only needed for the highest-fidelity DOCX→PDF route)

## What it does

- Converts and organizes PDF, DOCX, PPTX, Markdown and TXT collections
- Groups documents by topic (local embeddings), proposes a study order and flags likely curriculum gaps
- Searches the processed corpus with full-text, semantic or hybrid ranking
- Every file move goes through a reviewable dry-run plan, is hash-verified and can be rolled back

See the [README](https://github.com/tilikumotp/Kotanizer#readme) for details and the full environment-variable reference.

## Known limitations

- The OCR fallback reads at most 15 scanned pages per document by default (`OCR_MAX_PAGES`); raise it for whole scanned books.
- The installer is unsigned (see above).
- Clustering and sequencing are reviewable heuristics, not guarantees — check the preview before applying.
