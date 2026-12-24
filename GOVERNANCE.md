# Governance
- **Founder (John Njuguna Wainaina, system developer):** sets vision and priorities, appoints maintainers, approves licence, visibility and releases.
- **Maintainers:** review and merge; only they and the founder merge to `main`.
- **Decisions:** discussed in issues/Discussions; maintainers seek consensus, the founder decides disputes.
- **Succession:** appoint at least one second maintainer with admin access so the project does not depend on one person or AI tool.

## Module owners
| Subsystem | Responsible human |
|---|---|
| Native kernel, Core services, security, desktop, office, installer/ISO | **unassigned** |

A subsystem with no owner is not to be described as production-ready.

## Review and merging
- Every change to `main` goes through a pull request with passing `test` check. Outside pull requests also need the CLA (not yet active).
- One maintainer reviews; changes to security, updates, the installer or the kernel also need the founder's approval.
- Maintainers aim to respond within 14 days. Squash merge by default.
- While there is only one maintainer, the founder may merge their own pull requests after CI passes.
