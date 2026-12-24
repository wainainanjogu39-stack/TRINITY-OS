# Third-party components
Versions are not pinned unless shown. Licences are from general knowledge of each project and are
**not verified against the shipped copies**. Nothing below is vendored unless stated.

| Component | Version | Source | Licence (verify) | Used by | Modified |
|---|---|---|---|---|---|
| cryptography | unpinned | github.com/pyca/cryptography | Apache-2.0 or BSD-3 | core signing and encryption | no |
| pypdf | unpinned | github.com/py-pdf/pypdf | BSD-3 | PDF operations | no |
| Playwright (tests) | 1.56.1 in CI | github.com/microsoft/playwright | Apache-2.0 | UI tests | no |
| actions/checkout, upload-artifact | v4 | github.com/actions | MIT | CI | no |
| Debian packages (Linux kernel, firmware, Chromium, cage, PipeWire, nftables, bubblewrap, Plymouth, Inter and Noto fonts, others) | distro | iso/config/package-lists, installer/install.sh | various, including GPL and non-free firmware | installer/ISO | no |

## External network services referenced in code (terms to review)
DuckDuckGo, Bing, Brave, Wikipedia, Hacker News, meet.jit.si, api.pwnedpasswords.com, 1.1.1.1.

## Unresolved, for human review
- Origin of icons in desktop/js/icons.js, theme/CSS, and docs/*.docx.
- kernel/ (early experiment), packages/*.tpkg and definitions/: origin not verified.
- Redistribution terms for non-free firmware in any ISO.
- AI service terms that applied to earlier development.

The project's GPL-3.0-only licence does not relicense any third-party component or anything the founder lacks rights to.
