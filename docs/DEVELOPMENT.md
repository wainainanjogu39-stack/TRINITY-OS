# Development guide

## Prerequisites
| Tool | Version used for the last local test run | Needed for |
|---|---|---|
| Python | 3.12.3 | everything |
| cryptography, pypdf | not pinned | Core |
| git | any recent | `tools/ci_checks.py` |
| gcc / make / binutils | gcc 13.3.0 | native kernel |
| Node.js | 22 | desktop syntax check, UI tests |
| Playwright + Chromium | 1.56.1 in CI | UI tests |
| bubblewrap | distro | sandbox features |
| qemu-system-x86 | not yet tested | kernel boot |

CI runs on Ubuntu 24.04. Windows runs the desktop preview only and is untested; use WSL for kernel work.

## Set up, build, run, test
    git clone https://github.com/OWNER/TRINITY-OS.git && cd TRINITY-OS   # OWNER: the publishing account
    sudo apt-get update && sudo apt-get install -y git python3 python3-cryptography python3-pypdf gcc make binutils bubblewrap nodejs npm
    PYTHONPATH=core python3 -m trinity_core        # run; open the printed URL
    make -C native/kernel                          # build the native kernel
    python3 tools/ci_checks.py                     # syntax, secrets, dependencies (needs a git checkout)
    python3 tests/run_all.py                       # backend and native host suites
    npm install --no-save playwright@1.56.1 && npx playwright install --with-deps chromium
    node tests/test_sanitize.js && node tests/test_ui.js

There is no configure step.

## Layout
`core/` services (Python) → serves `desktop/` (vanilla JS) · `native/` separate own-kernel track ·
`installer/`, `iso/` deployment · `packages-src/` Store apps · `tools/`, `tests/`, `docs/`.
Read [ARCHITECTURE.md](ARCHITECTURE.md) before changing Core, security or the kernel, and [APP_SDK.md](APP_SDK.md) before writing a Store app.

## Adding or changing a module
- **Core:** add `core/trinity_core/<name>.py`, register its routes as neighbouring modules do, use `level="admin"` for destructive actions, add `tests/test_<name>.py` and list it in `tests/run_all.py`.
- **Desktop app:** edit or add a file in `desktop/apps/`, then run the UI test, which opens every registered app.
- Update `docs/FEATURES.json` and `docs/STATUS.md`. Do not raise a feature state without evidence.

## Troubleshooting
| Problem | Fix |
|---|---|
| `ci_checks.py` fails on `git ls-files` | You unpacked a zip: run `git init && git add -A` first |
| UI test shows "Session required" | An earlier run left a server on port 7793: `pkill -f "[t]rinity_core"` |
| Sandbox check fails | Install bubblewrap. On Ubuntu 24.04: `sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0` (lowers a system protection; use a test machine) |
| `ModuleNotFoundError: trinity_core` | Set `PYTHONPATH=core` |

## Checks CI cannot do
Record results with the *Hardware test result* issue template.
- **Kernel boot:** `cd native/kernel && make qemu-test` (CI tries this; it has never passed or been run).
- **Installer:** run `sudo ./installer/install.sh` in a disposable VM, reboot, complete the wizard.
- **ISO:** `sudo iso/build.sh`, boot in a VM with an empty disk. The installer asks for the disk and an administrator.
- **Real hardware:** boot, display, input, storage, network, audio, sleep.
