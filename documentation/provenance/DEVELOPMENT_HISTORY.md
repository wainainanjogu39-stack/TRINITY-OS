# Development history
**Before 2026-12-21: historical provenance not fully reconstructed.** There was no git repository in the
received package, so earlier dates, authors and commits are unknown and are not reconstructed here.

## 2026-12-21
- Received TRINITY-OS-2_0-Enhanced.zip. VERSION.json reads 1.0.0 "Aurora".
- Baseline before changes: core 160, hardening 28, AI manager 76, enterprise 82 checks passed; native host
  tests passed; the Safe Experiment sandbox smoke check failed (bubblewrap absent), yet the runner did not flag it.
- Added GitHub automation, CI, community files, provenance records and office audit.
- Fixed unsafe HTML loading in Write; made the test runner fail on failures.
- Founder asked for a licence to be chosen (Apache-2.0) and gave a contact address.
- Founder then chose GPL-3.0-only instead of Apache-2.0.
- Hardened the sync tool and replaced the sanitiser's blocklist with an allowlist.
