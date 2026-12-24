# TRINITY OS 1.0 "Aurora" — Explore • Create • Achieve

![TRINITY OS desktop](docs/media/screenshots/02-desktop.png)

[More screenshots](docs/media/screenshots/README.md)

![TRINITY OS desktop](docs/media/screenshots/02-desktop.png)

[More screenshots](docs/media/screenshots/README.md)

[Watch the 76-second tour](docs/media/trinity-os-tour.mp4)

> **Experimental / Development Preview. Not production-ready.** Some components are incomplete or not validated on real
> hardware. The native kernel has booted in QEMU only, and the installer and ISO have not been validated on real hardware.
> Contributions, reviews, testing and documentation improvements are welcome; read the project status and
> [contribution policy](CONTRIBUTING.md) first.

**Founded by John Njuguna Wainaina**, founder and system developer. See FOUNDER.md.

A Linux-based desktop operating system. **TRINITY Core** (services, security, storage, AI, automation) and **TRINITY Desktop**
(window manager, shell, 33 apps) are written from scratch in this repo; Linux provides the kernel and drivers.

## Project status
Experimental. Not production-ready, not independently reviewed. Feature states: docs/FEATURES.json and docs/STATUS.md.
The native kernel has booted in QEMU only, not on hardware. Licence: GPL-3.0-only (see LICENSE); paid support and custom work in COMMERCIAL.md. Contact: wainainanjogu39@gmail.com.
Targets: Debian/Ubuntu x86-64 (desktop edition), Windows (desktop preview, untested), BIOS x86-64 VM (native kernel, QEMU only).

Project: CONTRIBUTING.md · CODE_OF_CONDUCT.md · SECURITY.md · GOVERNANCE.md · docs/ROADMAP.md ·
docs/office/UNIVERSE.md · documentation/provenance/ · **Publish to GitHub: PUSH_INSTRUCTIONS.md**

## Component status
| Component | State |
|---|---|
| Core services and desktop (Linux) | Implemented; automated tests; deep app behaviour largely untested |
| Office apps, AI assistant, Sentinel security | Partial: lightweight versions, no independent review |
| Installer and ISO | Unverified on real hardware |
| Native kernel | Host unit tests; QEMU self-test passed; no hardware |
| Windows preview | Untested |
| UEFI / Secure Boot, USB, NVMe, GPU (native) | Planned |

## Quick start (Debian/Ubuntu, no installation)
    sudo apt-get install python3 python3-cryptography python3-pypdf
    PYTHONPATH=core python3 -m trinity_core     # open the printed URL

This runs on your real computer and is not a sandbox; see TESTING.md. Full setup: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
[Architecture](docs/ARCHITECTURE.md) · [Contributing](CONTRIBUTING.md) · [Security reporting](SECURITY.md) · [License](LICENSE)

## Install (automatic, unattended)
On any Debian/Ubuntu-family machine (fresh install, VM or existing PC):

    sudo ./installer/install.sh        # installs deps, services, desktop session; nothing to answer

Reboot → TRINITY boots straight into its desktop; the first-run wizard (language, account, privacy, accessibility) takes ~1 minute.
Try without rebooting: `trinity desktop`.  Remove: `sudo installer/uninstall.sh [--purge]`.

### Bootable USB image (ISO)
`sudo iso/build.sh` (Debian/Ubuntu host with internet; needs live-build, debootstrap, xorriso) produces `dist/trinity-os-1.0.0-amd64.iso`.
Boot menu: Try (live) or Install. The installer asks which disk to use (choose guided encrypted LVM for disk encryption)
and asks you to create an administrator. TRINITY itself runs as a locked account without sudo.
Administration: press Ctrl+Alt+F2 and log in as the administrator. Debian security updates install automatically.
**Status: the ISO scripts are NOT boot-tested** (authoring sandbox had no Debian mirror/qemu access). See docs/STATUS.md.

## Develop / test
    python3 tests/run_all.py report.txt # all suites; test_core.py boots a real Core (160 checks), test_aimanager.py (76)
    node tests/test_ui.js               # headless-Chromium UI test: wizard, lock, all apps, search
    python3 tools/build_release.py      # dist/ tarball + signed update bundle
Run locally: `PYTHONPATH=core python3 -m trinity_core` then open the printed URL.

Native kernel track: native/README.md (now includes the TFS filesystem and a network core). Enterprise: core/trinity_core/fleet.py, privatespace.py.
Docs: docs/STATUS.md (what is real vs partial vs missing, per spec section), docs/ARCHITECTURE.md, docs/APP_SDK.md.
