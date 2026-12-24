# TRINITY threat model (Linux Edition Core + Native kernel)

Scope: TRINITY Core (local HTTP service), desktop, update/package paths, credential vault, AI System Manager, native kernel. This is an engineering threat model, **not an independent review**.

## Assets
User files and credentials (web vault, accounts), the integrity of TRINITY code and updates, the audit trail, and the user's control over system changes.

## Trust boundaries
1. Browser/desktop -> Core API on `127.0.0.1` (session token cookie/header; Host check against DNS rebinding).
2. Core -> OS (terminal, processes, apt, systemd) after policy checks.
3. Untrusted inputs: web pages (sanitised proxy), downloaded files (Sentinel), `.tpkg` packages, update bundles, AI/agent requests.
4. Native: user mode -> kernel through `int 0x80` only.

## Threats and controls
| Threat | Control | Test | Residual risk |
|---|---|---|---|
| Other site/process calls the local API | session token, Host allow-list, JSON-only POST | test_core security | A local process running as the same user can read the token file |
| Session theft used for destructive changes | **Step-up**: routes with `level="admin"` (update apply/install/rollback, account delete, trust-modified-files, AI autonomy) need an elevation grant from the admin password (5 min, brute-force lockout) | test_core | Same-user malware that sees the password |
| Malicious/downgraded update | Ed25519 signatures, checksum, strict manifest, anti-rollback, restore point first | test_hardening | Dev signing key must be replaced before release |
| Bad update bricks the system | **Trial boot**: new version is pending until healthy 30 s; 2 unconfirmed boots or a failed health check restore the previous slot automatically | test_aimanager | Not exercised with real systemd; failure before Core starts is only caught by the restart count |
| Tampered audit log | SHA-256 hash chain, `/api/audit/verify` | test_hardening | A root attacker can truncate the tail |
| Vault key exposure / stale key | PBKDF2 + Fernet, 15 min unlock sessions, **master-password rotation** re-encrypts atomically and kills old sessions | test_core | No hardware-backed keys; no recovery key workflow yet |
| AI/agent runs unsafe commands | **No shell path**: typed allowlisted actions, strict param schema, risk classes, autonomy levels, bounded auto budget, dry-run, checkpoint, rollback, forbidden list, high-risk needs approval + elevation | test_aimanager | Rule-based only; actions are only as safe as their implementation |
| Malicious package | signature + manifest validation + permission display | test_core / test_hardening | Permissions are declared, not sandbox-enforced for every API |
| Lost vault/Private Space password | Recovery key (shown once, single use, wraps data key, throttled) | test_enterprise | Whoever holds the recovery key can open the data |
| Rogue/forged fleet configuration | Org-signed monotonic profiles, device-side allowlist re-validation, one-time expiring enrollment tokens, hashed device secrets, no remote code path | test_enterprise | Manager host compromise = fleet compromise; keep org key offline-capable |
| Remote support abuse | User-granted, <= 60 min, read-only diagnostics, visible notification, revocable, audited | test_enterprise | Diagnostics reveal health/audit metadata |
| Native: crash corrupts filesystem | Write-ahead journal + CRC, replay on mount, fsck | native test_fs (power cut at every write) | Assumes atomic 512-byte sector writes; not tested on real media |
| Native: malformed/hostile packets | Length/checksum validation, default deny, spoof/smurf guards, rate limit | native test_net (200k fuzz frames) | No TCP; never on a real wire |
| Native: hostile syscall args | pointer validation, capability checks, bounded lengths | native unit tests | QEMU self-test only; no fuzzing yet |
| Native: process reads kernel/other memory | per-process page tables, NX, W^X, guard pages | native unit tests | Not verified on hardware; no SMP |

## Open (do not claim otherwise)
Independent penetration test; Secure Boot/UEFI; per-app sandbox enforcement of every permission; disk encryption; syscall fuzzing; remote-forwarded audit logs; CVE process.
