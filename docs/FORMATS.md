# TRINITY Office format 1
TRINITY's own open file format. It is plain UTF-8 text, not a zipped XML package.

    TRINITY-OFFICE 1
    kind: text
    saved: 2026-12-22T10:00:00.000Z
    check: 1a2b3c4d

    <content>

| Extension | kind | Content after the blank line |
|---|---|---|
| .twd | text | HTML (sanitised when opened) |
| .tgr | grid | JSON: cells, validation rules |
| .tsl | deck | JSON: slides |
| .tmo | motion | JSON: clips (media is referenced by path, not embedded) |

`check` is FNV-1a 32 of the content with LF line endings. It detects accidental damage only, not tampering.
A damaged file still opens, with a warning. Files saved before format 1 (no header) still open.
Microsoft Office cannot open these files. To share: Write saves .html/.txt, Grid saves .csv.
