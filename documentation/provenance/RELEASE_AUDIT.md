# Release audit
No release has been approved.

## Checklist (all required before tagging)
- [ ] Release commit and build environment recorded
- [ ] `tools/ci_checks.py`, `tests/run_all.py`, UI tests: output retained
- [ ] QEMU boot result recorded (or kernel labelled experimental)
- [ ] Provenance, third-party licences and notices reviewed
- [ ] Security review and known limitations written
- [ ] Docs and public claims match evidence
- [ ] Signing key generated outside the repository; checksums published
- [ ] Approver named

## Working-tree check, 2026-12-21 (not a release)
Environment: Linux 6.18.44-fc-v3140 x86_64, Python 3.12.3, gcc (Ubuntu 13.3.0-6ubuntu2~24.04.2) 13.3.0, node v22.24.0

Results: core 160, hardening 28, AI manager 76, enterprise 82, GitHub sync 5: passed (7 after later hardening, retested with sanitiser and UI tests). Native host tests
(303, 205, 160, 5858): passed. UI test and sanitiser test: passed. **Failed: smoke_new.py sandbox check**
(bubblewrap not installed here). QEMU boot: not run (no QEMU). GitHub CI, Windows and Linux setup against
real GitHub: not run.
