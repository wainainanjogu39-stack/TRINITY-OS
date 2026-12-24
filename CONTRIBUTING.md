# Contributing

## Setup
Full guide: docs/DEVELOPMENT.md.
Linux/TRINITY: `sudo apt-get install python3 python3-cryptography python3-pypdf gcc make bubblewrap`
Windows: Python 3.12 and `pip install cryptography pypdf` (desktop only; kernel work needs Linux or WSL).

## Workflow
1. Open or choose an issue. Discuss large design changes first.
2. Fork, branch from `main` (`fix/...`, `feat/...`, `docs/...`), keep the change focused.
3. Run `python3 tools/ci_checks.py` and `python3 tests/run_all.py`. UI changes: `node tests/test_ui.js`.
4. Open a pull request. A maintainer reviews quality, security, compatibility, docs and tests, then merges.
   Contributors are credited in release notes.

## Standards
Match the surrounding style (no formatter is enforced yet). Add a test with each behaviour change.

## Disclosure and rights
State any third-party code (source and licence) and any material AI assistance. You must review and
understand what you submit. The project is GPL-3.0-only. You keep the copyright in your contribution,
and by submitting it you agree to license it under GPL-3.0-only. Submit only work you have the right to
license this way, including any permission needed from your employer. No separate agreement is required. Questions: wainainanjogu39@gmail.com.

## Labels
`needs-triage` new · `good first issue` small and well defined · `help wanted` · `security` hardening only (report vulnerabilities privately).
