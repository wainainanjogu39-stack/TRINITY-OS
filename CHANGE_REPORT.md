# Change report (2026-12-21)

## Added
- .gitattributes
- .github/CODEOWNERS
- .github/ISSUE_TEMPLATE/bug.md
- .github/ISSUE_TEMPLATE/docs.md
- .github/ISSUE_TEMPLATE/feature.md
- .github/ISSUE_TEMPLATE/security.md
- .github/PULL_REQUEST_TEMPLATE.md
- .gitignore
- CODE_OF_CONDUCT.md
- CONTRIBUTING.md
- FOUNDER_REPORT.md
- GOVERNANCE.md
- LICENSE
- PUSH-TO-GITHUB.bat
- PUSH_INSTRUCTIONS.md
- SECURITY.md
- THIRD_PARTY_NOTICES.md
- desktop/js/sanitize.js
- docs/OFFICE_AUDIT.md
- docs/REPOSITORY_STRUCTURE.md
- docs/ROADMAP.md
- docs/office/UNIVERSE.md
- documentation/provenance/AI_ASSISTANCE.md
- documentation/provenance/CODE_ORIGIN.md
- documentation/provenance/DEVELOPMENT_HISTORY.md
- documentation/provenance/RELEASE_AUDIT.md
- documentation/provenance/THIRD_PARTY_COMPONENTS.md
- push-to-github.sh
- tests/test_github_sync.py
- tests/test_sanitize.js
- tools/ci_checks.py
- tools/github_sync.py
- tools/initial_issues.json

## Modified
- .github/workflows/ci.yml
- README.md
- desktop/apps/office.js
- tests/run_all.py

## Commands run
tests/run_all.py, native make test and make, tests/test_ui.js, tests/test_sanitize.js, tests/test_github_sync.py, tools/ci_checks.py. Results: documentation/provenance/RELEASE_AUDIT.md

## Follow-up (same day)
Added LICENSE (Apache-2.0) and NOTICE; contact address; sanitiser allowlist; sync tool hardening and 2 more tests. Rerun: all passed except the smoke_new.py sandbox check (bubblewrap missing).
Licence then changed to GPL-3.0-only at founder request (LICENSE, NOTICE and docs updated).
Added COMMERCIAL.md, draft CLA.md, TRADEMARKS.md and an inactive FUNDING.yml; outside contributions held until the CLA is reviewed.
Added SPDX copyright notices to source files in core, desktop, native and tools, and PROTECTION.md.
Added John Njuguna Wainaina as founder and system developer: FOUNDER.md, CITATION.cff, README, NOTICE, CLA, governance, copyright headers, desktop About.
Review follow-up: removed passwordless sudo; added iso-boot workflow, tests/iso_boot.sh, external review scope, hardware report template; test runner now leaves a partial report if interrupted.
Added local test launchers (TEST-ON-MY-PC.bat, test-on-my-pc.sh, TESTING.md); they do not upload anything.

## CyberShield additions (through v5)
- Vulnerability matching (imported OSV feed), file integrity baselines, continuous re-check every 60 s, incident grouping
- Authorization scope, port audit with service banners, host discovery, web/API check, password hash audit, hardening audit
- Startup-entry baseline, forensic cases, raw image triage, timeline
- Wi-Fi, network and integrity status, sensitive-text search, audit search, AI explanations, code review, remediation script
- HTML and PDF reports, SBOM, dependency check tool

### Not done or not verified
Autonomous SOC response, filesystem/deleted-file and process-memory reconstruction, TRINITY Secure Boot,
per-app firewall, enforced app permissions, disposable labs, independent security review, native kernel on real
hardware, browser testing of the new buttons. `smoke_new.py` fails where bubblewrap is missing.

- v6: rule-based response to monitored changes (observe by default, approve, or auto); reversible quarantine only, at most 5 per pass. Covers baselined files and startup entries, not processes or network traffic.
- v7: fixed auto mode re-quarantining a restored file. Restored content is allowed until it changes.
- v8: Sentinel opens in Standard Mode (plain-language Home and Quarantine); technical tabs are in Cyber Mode. This is a display choice, not an access control. Not yet desktop-wide.
- v9: Standard Mode also hides advanced apps from the launcher and search (switch is in Sentinel; display only). Added a PCI driver check. Hardware compatibility and production readiness are NOT verified.
