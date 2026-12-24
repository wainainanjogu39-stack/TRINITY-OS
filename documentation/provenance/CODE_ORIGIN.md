# Code origin
Historical provenance not fully reconstructed. office.js and tests/run_all.py received AI-assisted edits on 2026-12-21.

| Path | Purpose | Status | Origin | Dependencies | Test |
|---|---|---|---|---|---|
| native/kernel | Standalone x86-64 kernel | host unit-tested; QEMU self-test passed | origin not yet verified | gcc, binutils | `cd native/kernel && make test / make qemu-test` |
| kernel | Early boot experiment | unverified | origin not yet verified | gcc | `none` |
| core/trinity_core | Services, security, storage, AI, fleet | unit-tested | origin not yet verified | cryptography, pypdf | `python3 tests/run_all.py` |
| desktop/js, desktop/css | Shell and window manager | headless browser tested | origin not yet verified | browser | `node tests/test_ui.js` |
| desktop/apps | Applications incl. office.js | apps open; behaviour largely untested | origin not yet verified | browser | `node tests/test_ui.js` |
| desktop/js/sanitize.js | Cleans opened HTML documents | one browser test | AI-assisted (Claude), awaiting human review | browser | `node tests/test_sanitize.js` |
| installer, iso | Install and image scripts | not run on real system | origin not yet verified | apt, live-build | `none` |
| windows | Windows launcher | unverified |
| packages, packages-src, definitions | Sample apps and threat definitions | partly exercised by core tests | origin not yet verified | none | `python3 tests/test_core.py` |
| tools | Release, packaging, GitHub sync | sync tested locally; others unverified | mixed: github_sync.py and ci_checks.py AI-assisted, awaiting review; rest origin not yet verified | git, gh | `python3 tests/test_github_sync.py` |
