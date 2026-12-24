# Roadmap
| Stage | Deliverable | Evidence needed | State |
|---|---|---|---|
| A | Repository foundation | clean clone, CI passing, claims reviewed | files added; CI not yet run on GitHub |
| B | Office audit | matrix with repeatable tests | source audit done; tests missing |
| C | Design system, document model, autosave, undo, accessibility | persistence tests | planned |
| D | Write and Grid depth | round-trip tests | planned |
| E | Stage and PDF depth | output inspection | planned |
| F | Vault, Flow, Sign, Meet, Knowledge, Publish | end-to-end and permission tests | planned |
| G | AI and offline collaboration | privacy and sync tests | planned |
| H | Release readiness | quality gates | planned |

## Quality gates
Every advertised feature has a test or labelled manual check; no silent data loss; autosave/recovery tested
under interruption and low storage; keyboard and screen-reader checks; performance on documented hardware;
fuzzing of parsers; licence inventory per release; release notes label experimental and unsupported items.

## Evidence package still needed
Full kernel architecture document; pinned toolchain and reproducible builds; boot logs from VM and hardware;
coverage; hardware matrix (docs/HCL.md is empty); security design (updates, incident response); benchmarks;
independent review with published findings; tagged releases with known issues and recovery paths.
