# Honest status (v1.0.0)

## Verified here
- Backend: 133 automated checks pass (security, files, Sentinel, Time Machine, Store/trust, PIM, AI/Intent, automation, Continuity between two real Core instances, PDF, accounts, updates).
- Desktop: loads in headless Chromium, wizard + lock screen work, all 32 apps open with no JS/HTTP errors (`tests/test_ui.js`). Deep per-app behaviour (e.g. Pixel drawing, Motion render, 3D) was NOT exercised by automation, so expect bugs.
- Installer: run in staged mode (`--root`); the installed copy boots; a tampered update is refused; a signed update applies.

## NOT verified
- `installer/install.sh` real-mode (apt, useradd, systemctl, autologin session) — never run on a real machine.
- `iso/build.sh` and the preseed — never run; no boot test on real hardware or a VM. Treat as a starting point.
- Real hardware paths (Wi-Fi, Bluetooth, audio, brightness) rely on tools that weren't present here.

## Spec coverage (by area)
| Area | State |
|---|---|
| Kernel, drivers, bootloader | Linux/Debian, not original |
| Graphical installer / driver recovery | Automatic scripted install; no graphical installer UI, no driver-recovery UI |
| Desktop shell, windows, search, Control/Notification Center, accessibility | Built |
| Apps: Files, Write, Grid, Stage, PDF, Mail, Calendar, Notes, Tasks, Pixel, Motion, Media, 3D, Code, Terminal, Archive, Capture, Meet, Cloud, Backup, Store, Game | Built as lightweight versions; Meet = Jitsi links, Game = library/controller hub (no Proton bundled) |
| Browser | Reader-mode proxy + password vault + guard; full engine = Chromium launcher (not an original engine) |
| Sentinel | Signature+heuristic scanner, realtime, ransomware guard, quarantine, nftables rules; not a commercial-grade AV |
| AI assistant | Built-in offline rules + Ollama/cloud opt-in |
| Innovations: Living Workspace, Intent Desktop, Continuity Fabric, Personal Data Compass, System Time Machine, Adaptive Device Intelligence (partial), Unified App Trust, Offline-Ready Cloud, Knowledge Graph, Universal Automation, Accessibility Personalization, Digital Legacy | Built |
| Innovation: Safe Experiment Mode | Added, UNTESTED; needs bubblewrap. Scripts and programs only (no installers, no fork-count limit) |
| Updates, SDK, packages | Built (signed). The dev signing key in `signing/` must be replaced before any real release |
| Self-healing (code snapshot/restore) and organisation policy | Added, UNTESTED. Cannot repair a Core that fails to start; policy is not protection against the device owner |

## Update: blueprint implementation
- **Native kernel** (`native/`, see native/README.md): new freestanding x86-64 kernel with PMM/VMM/heap, scheduler, ring 3, ELF loader, syscalls, drivers, GPT/initramfs. 508 host unit checks pass (ASan/UBSan). **Never booted** (no QEMU available): treat as unverified until `make qemu-test` passes.
- **Core hardening** (tests/test_hardening.py, 25 checks): hash-chained tamper-evident audit log (`GET /api/audit/verify`), `GET /api/health`, strict package-manifest schema validation, update anti-rollback (non-newer bundles refused).
- Still open from the blueprint: UEFI/Secure Boot, independent security review (route authorization levels, vault key rotation and trial-boot rollback were added later, see below).

## Update: Blueprint 2.0 implementation pass
Added in this pass (all `unit-tested`, none hardware- or security-reviewed):
- **AI System Manager** (`core/trinity_core/aimanager.py`, desktop app "System Manager"): health monitor, diagnostic engine, policy engine (autonomy levels 0-3, risk classes, bounded auto budget), typed allowlisted repair actions with dry-run, checkpoint and rollback, maintenance plans, approvals, `aim.*` audit events. High-risk actions always need approval plus admin confirmation. No shell path, no model; not a Driver Assistant or Resource Optimizer yet.
- **Route authorization levels**: `route(..., level="admin")` + `POST /api/auth/elevate` (5-minute step-up grant). Applied to update apply/install/rollback, account deletion, trusting modified files, AI autonomy changes. Desktop asks for the admin password transparently.
- **Vault key rotation**: `POST /api/web/vault/rotate` (atomic re-encryption, old sessions invalidated).
- **Trial boot + automatic rollback** for updates (A/B-equivalent via versioned slots and an atomic symlink).
- Docs: `SYSCALL_ABI.md`, `BOOT_PROTOCOL.md`, `THREAT_MODEL.md`, `HCL.md` (no tested hardware), `FEATURES.json` (machine-readable feature states; validated by `tests/test_hardening.py`).
- Tests: `tests/test_aimanager.py` (76 checks), 27 new API checks in `tests/test_core.py`.

(Superseded by the next section.)

## Update: second implementation pass (open items)
All `unit-tested` only; none run on hardware or independently reviewed.
- **Vault recovery key** (`/api/web/vault/recovery/create|use`): 160-bit key shown once; only a wrapped blob is stored; rotation invalidates old recovery keys.
- **Private Space** (`privatespace.py`, `/api/private/*`): envelope encryption (random data key wrapped by password and by recovery key), encrypted file index, throttled unlock. File-level protection inside TRINITY, NOT full-disk encryption.
- **Fleet** (`fleet.py`, `/api/fleet/v1/*`): org Ed25519 key, one-time enrollment tokens, signed monotonic configuration profiles with a strict settings allowlist, patch rings with automatic rollout pause on failures, compliance reports, user-granted time-limited read-only support sessions, audit export. Not built: SSO/MFA, remote control, MDM wipe.
- **Native TFS** (`native/kernel/fs/tfs.c`): writable filesystem with write-ahead journal and fsck/repair. Atomicity verified by cutting power at every write of six operations. Not yet wired to a block driver or the kernel VFS.
- **Native network core** (`native/kernel/net/net.c`): Ethernet/ARP/IPv4/ICMP echo/UDP, default deny, spoof/smurf guards, echo rate limit, bounded ARP cache, fuzzed. No NIC driver, no TCP/IPv6/DHCP/DNS.
- Tests: `tests/test_enterprise.py` (82), native `test_fs` (160) and `test_net` (5858).

Cannot be done from this environment, so still open: UEFI/Secure Boot (no OVMF/QEMU to verify), full-disk encryption (installer/LUKS, no hardware here), USB/NVMe/virtio/GPU drivers, TCP/IPv6, local AI model runtime, independent security review and pen test (needs an external party). See FEATURES.json.

## 2026-12-21 review follow-up
- Removed passwordless sudo from the ISO hook (it allowed full root). `trinity lan` and `trinity install-engine`
  no longer work from the ISO's locked account until an administrator sets up sudo.
- Added an ISO build-and-boot workflow (never run yet). Native kernel boot is checked by the `kernel-boot` CI job.
- Still unverified: kernel boot, ISO boot, hardware support, security review, real-world reliability.

## 2026-12-22 local check
Fixed a duplicate import in `desktop/js/shell.js` that stopped the desktop loading (the 2026-12-21 UI result did not apply to that file as packaged).
After the fix: ci_checks, all 7 suites, sanitiser and UI tests passed; native kernel built. GitHub Actions, QEMU, installer and ISO: not run.

Native kernel: fixed a boot-time page fault found by code review (ACPI search read unmapped page 0). Still never booted.

## 2026-12-22 Tasks, Calendar, Contacts, Mail and assistant fixes
Fixed after code review; checks in `tests/test_pim_ai.py`. Mail tested against a fake server only; new screen controls not clicked through.
Added later: mail passwords encrypted (key in mail.key; protects store copies, not against someone who can read all your files), vCard/CSV contact import,
common complex repeat rules, re-import updates events. Sub-daily, BYWEEKNO and BYYEARDAY rules still import as one event.
Kernel and ISO not booted; real-mode installer not run.
No independent security review.

## 2026-12-22 QEMU boot
The maintainer supplied a QEMU log (`docs/evidence/qemu-boot-2026-12-22.txt`): the self-test build reported PASS and the normal build reached the kernel shell.
This replaces the "never booted" statements above. The log is abridged, does not name the source revision, and was not reproduced by the assistant that filed it.
Still unverified: physical hardware, ISO, real-mode installer, independent security review.

## 2026-12-22 Session token and test runner
The session token is now renewed after each reboot (every start where no boot id exists, such as Windows). A Core restart within the same boot keeps it.
`tests/run_all.py` now also runs the nine suites it was missing, plus `test_token.py`.

## 2026-12-22 ISO installer changes (NOT built or booted)
Installer now asks for disk and administrator; TRINITY runs as a locked service account; automatic Debian security
updates and Debian sources added; preseed moved into the installer initrd; image build stops on install errors.
The "Automatic install" menu entry was removed. All of this needs the VM checks before it is relied on.
