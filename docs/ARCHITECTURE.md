# Architecture
- **Kernel/drivers/boot:** Linux (Debian base). Not rewritten.
- **TRINITY Core** (`core/trinity_core`, Python stdlib + optional `cryptography`, `pypdf`): one HTTP service on 127.0.0.1:7777.
  Modules: files, hardware, sentinel, vault (Time Machine/backup), trust (Store/permissions/Compass), knowledge (graph/AI/Intent),
  automation, workspace (Continuity/Cloud/Legacy/Accessibility), system (settings/accounts/update/terminal), pim (calendar/mail/web/vault).
- **Security model:** per-boot session token (cookie/header), Host allowlist, JSON-only POST, path sandbox to the user dir, Ed25519-signed
  definitions/packages/updates, PBKDF2+Fernet encryption, SSRF-safe web proxy, sandboxed iframes + capability broker for Store apps.
- **TRINITY Desktop** (`desktop/`, vanilla ES modules): window manager (snap, 4 desktops), taskbar, launcher, search+Intent, Control Center,
  notifications, lock screen, wizard, 32 apps. Shown full-screen by Chromium inside `cage` (kiosk) via `trinity-session.service`.
- **Install layout:** `/opt/trinity/versions/<v>/` + `current` symlink; updates are signed bundles, atomic switch, rollback; services restart via exit code 75.
- **Two editions:** Linux Edition (above) and Native Edition (`native/`, own kernel, no Linux at runtime; early stage). Shared contract = syscall ABI (`native/kernel/include/uapi`) and, later, Core service APIs.
