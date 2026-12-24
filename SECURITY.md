# Security
**Report privately:** repository Security tab, "Report a vulnerability" (GitHub enables this for public
repositories; the founder must switch it on). Until then, or if it is unavailable, email wainainanjogu39@gmail.com. Never post
exploit details or secrets in an issue.

**Supported versions:** none are declared production-ready. Fixes go to `main`.
**Disclosure:** we aim to agree a disclosure date with the reporter after a fix is available.

No part of TRINITY has had an independent security review. See docs/THREAT_MODEL.md.

## Handling reports (targets, not guarantees)
1. Acknowledge within 7 days.
2. Reproduce and rate severity (critical, high, medium, low) within 14 days.
3. Fix privately in a GitHub security advisory, with a regression test.
4. Publish the fix and advisory, crediting the reporter if they wish; request a CVE where warranted.

## What is and is not in place
Unit-tested: session auth, step-up admin confirmation, hash-chained audit log, signed updates, encrypted vault.
Partial: package permissions (not sandbox-enforced for every API), malware scanning (signatures and heuristics).
Not done: independent review or penetration test, Secure Boot, disk encryption, syscall fuzzing. Details: docs/THREAT_MODEL.md and docs/FEATURES.json.
