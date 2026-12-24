# Versioning and releases
- Product version: `VERSION.json`, currently **1.0.0 "Aurora"**, a development preview.
- "v9.1" names a working package snapshot. It is not a release number and should not be used as a tag.
- Tags follow semantic versioning: `v1.0.0-alpha.1`, `-alpha.2`, ... marked as pre-release on GitHub.
- No release is marked stable until build, install, boot and core functions are validated (documentation/provenance/RELEASE_AUDIT.md).

## Draft notes: v1.0.0-alpha.1 (not released)
- **New:** contributor documentation; repository policies.
- **Fixed:** duplicate `visible` import in `desktop/js/shell.js` that stopped the desktop loading.
- **Known limitations:** native kernel booted in QEMU only; installer, ISO and Windows preview unverified; CI not yet run on GitHub; CLA is a draft.
- **Tests (local, 2026-12-22):** ci_checks, run_all (7 suites), sanitiser and UI tests passed; native kernel builds. No boot test.

- **Fixed:** native kernel read unmapped page 0 during startup (found by code review; boot not yet verified).
- **Fixed:** data-loss problems in the office and code editors (docs/OFFICE_AUDIT.md).
- **Fixed:** switching notes just after typing could overwrite another note; Pixel, 3D and Motion now warn before closing with unsaved work.
- **New:** TRINITY Office format 1 (docs/FORMATS.md); Motion project save and open.
- **Fixed:** backup could delete other .json files in the destination; changing the backup password could make backups unrestorable; restore now takes a checkpoint first.
- **Fixed:** Core could stay running for up to 30 s after a shutdown request.
