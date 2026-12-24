# App SDK
A Store app is a `.tpkg` zip: `manifest.json` (id, name, version, publisher, permissions[], entry), `index.html` etc., `CHECKSUMS`, `SIGNATURE`.
Build/sign: `python3 tools/pack.py packages-src/<app>`. Unsigned packages need explicit user consent; tampered ones are refused.
Apps run in a sandboxed iframe (CSP, no network) and talk to the OS only through `window.trinity`:
`trinity.storage.get/set(key)`, `trinity.files.read/write(path)` (needs `files.*` permission, prompts the user), `trinity.notify(title, body)`.
Every permission use is logged and visible in Compass; users can revoke any grant. Examples: `packages-src/*`.

## Publishing and dependencies
1. `python3 tools/keygen.py my.key` (keep `my.key` secret), then register the printed public key in Developer Publishing; an admin approves it.
2. Set `publisher` in `manifest.json` to that name. Optional: `"dependencies": {"app-id": ">=1.2.0"}`.
3. `python3 tools/pack.py myapp --key=my.key`, then submit the `.tpkg`.

Publishing is to this device’s store only. Dependencies control install order; apps cannot yet call each other.
