# Repository structure
The plan suggests boot/, kernel/, drivers/... folders. Working code was **not moved**; this maps them.

| Plan folder | Current location |
|---|---|
| boot, kernel, drivers, filesystem, networking, security | native/kernel/{boot,arch,dev,fs,net,security,...} |
| system, ai-engine | core/trinity_core |
| desktop/apps/office/* | desktop/apps/office.js (audit: OFFICE_AUDIT.md; plans: office/UNIVERSE.md) |
| sdk | docs/APP_SDK.md, tools/pack.py |
| tests, docs, .github | same |
