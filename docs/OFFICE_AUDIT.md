# Office module audit (desktop/apps/office.js)
From reading the source. Only "app opens" is covered by automated UI tests; features below are **not** behaviour-tested.
Imports: js/core.js, js/shell.js, js/sanitize.js. File and PDF operations use Core `/api/files/*` and `/api/pdf/*`.

| App | Implemented in source | Gaps and risks |
|---|---|---|
| Write | Rich text, 5 templates, tables, images, comments, find/replace, print, export HTML/TXT/Markdown/.doc (HTML) | No DOCX/ODT. Autosave file is written but never restored. Find/replace edits raw HTML and can corrupt markup. Uses deprecated `execCommand`. |
| Grid | 60x16 grid, common formulas, sort, filter, bar/line/pie chart, pivot, validation, CSV/TSV, .tgr save | No XLSX/ODS. Sorting moves formulas without adjusting references (wrong results possible). Cells outside 60x16 are not shown. Validation is not saved. |
| Stage | Title/content slides, 4 themes, transitions, notes, presenter view, HTML export, print | No PPTX/ODP. Two layouts only. |
| PDF | Browser viewer, side-car page notes, merge, extract, rotate, info | No forms, signing, redaction or comparison. Notes are not embedded in the PDF. |

## Update 2026-12-22
Fixed: Write autosave restore (including never-saved documents), find/replace no longer edits markup or deletes on a plain search, .txt/.md save as text, large documents reopen, Grid sort keeps row formulas and total rows and saves validation, discard warnings in Write/Grid/Stage/Code. tests/test_office.js covers sort, replace and autosave restore only. Find does not match text split across formatting. No DOCX/XLSX/PPTX.
