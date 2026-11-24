# Kotanizer v1.0.0 — Windows

Local-first document organizer, converter and study-book compiler. Documents never leave your machine.

## Downloads

| File | Size | Notes |
| --- | --- | --- |
| `Kotanizer-Setup.exe` | 341.8 MB | Installer (per-user install, Inno Setup) |
| `Kotanizer-Windows-x64.zip` | 364.3 MB | Portable: extract and run `Kotanizer.exe` |

Both bundles are built from the same commit and ship the bundled Model2Vec embedding model, so semantic search, clustering and Kitaplık work offline out of the box.

## SHA-256

```
225c5a36f13b9c6998c6a8df81e159805e260a2f93ca0f77fc4ff2603b23c33a  Kotanizer-Setup.exe
6117e1222d0d6bf608e5aae4e9de21d2717060c7205c5f3beaf158c5e0ce5e81  Kotanizer-Windows-x64.zip
```

Verify with PowerShell:

```powershell
Get-FileHash .\Kotanizer-Setup.exe -Algorithm SHA256
```

## ⚠️ The installer is not code-signed

Windows SmartScreen will show "Windows protected your PC" on first run, and some antivirus engines may flag PyInstaller bundles as false positives.

To proceed: **More info → Run anyway**. The SHA-256 values above let you confirm the download was not modified. Code signing may be added in a future release.

## Security baseline in this build

- The local API only accepts `127.0.0.1`, `localhost` and `testserver` host headers, which blocks DNS-rebinding attempts from other sites.
- `/api/open-file` only launches documents, images and `.html` files, so the local API cannot be used to start an arbitrary executable.
- No document, embedding or query leaves the machine. The only network access is the optional one-time Turkish OCR model download (see the README).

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
