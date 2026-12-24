# Founder report

## Decisions needed before going public
1. Licence: GPL-3.0-only, your choice on 2026-12-21 (replaced Apache-2.0 before publication). Confirm with legal advice before going public;
   copies already released stay under it. Contributions are accepted under GPL-3.0-only; no CLA.
2. Which components and assets are safe to publish, including docs/*.docx and icons.
3. Official name, logo, website. Contact is wainainanjogu39@gmail.com (visible to everyone once public).
4. Maintainers and module owners.
5. Public roadmap approval. Then change visibility yourself on GitHub.

## Revenue (see COMMERCIAL.md)
- Confirm your legal name.
- Code origin is not yet verified; AI-assisted code may have limited copyright protection.
- Check the TRINITY name is free to use before registering it.

## Risks
- Security fix in Write: the old filter let a crafted document run script inside the desktop. Other
  input paths have not been reviewed.
- Native kernel has booted in QEMU only; the `kernel-boot` CI job has not been confirmed.
- Automatic sync uploads every new file in this folder to `dev`. Keep private files elsewhere.
  Secret detection is pattern-based and can miss things.
- Generated TRINITY-Setup.bat and kernel/trinity.img are left out of git; the .bat is out of date.
- Branch protection on private repositories needs a paid GitHub plan.
- README and docs/STATUS.md contain older test counts.
