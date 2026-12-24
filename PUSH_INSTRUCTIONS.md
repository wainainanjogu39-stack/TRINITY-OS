# Push TRINITY OS to GitHub

## Publishing a public repository
Do this by hand. The setup scripts further down are for **private founder development**.
1. Finish the checklist in documentation/provenance/RELEASE_AUDIT.md for licences and secrets.
2. Start a clean copy without private history, then inspect what will be published:

        git init -b main && git add -A
        git status                      # read every file name
        python3 tools/ci_checks.py      # recognises only common key formats
        git commit -m "Initial public import"
        git log -p --all | less         # review history; a scanner such as gitleaks is also advisable

3. On github.com create an **empty** repository, then:

        git remote add origin https://github.com/OWNER/TRINITY-OS.git
        git remote -v                   # confirm the destination
        git push -u origin main

4. Confirm the visibility shown on the repository page. Never commit passwords, tokens, keys or personal data.
   If a secret was ever pushed, revoke or rotate it: deleting the file is not enough.
5. In Settings: protect `main` (require a pull request, one maintainer review and the `test` check), enable private
   vulnerability reporting, secret scanning, push protection, Dependabot alerts, Issues and Discussions, and create the
   labels bug, enhancement, documentation, good first issue, help wanted, security, needs-triage, hardware.

---
# Private founder development

First: create a free account at github.com. Unzip into a permanent folder (for example
`Documents\TRINITY-OS`); do not run from inside the zip or move the folder afterwards.

## Windows
Double-click **PUSH-TO-GITHUB.bat**. Accept any install prompts. When a browser opens, sign in to GitHub
and enter the code shown in the window.

## TRINITY, Debian, Ubuntu
    cd ~/TRINITY-OS
    sh push-to-github.sh
You may be asked for your computer password (to install git and gh), then sign in to GitHub.

## What setup does
Creates a **private** repository `TRINITY-OS`, uploads `main` and `dev`, adds issues, tries to protect
`main`, and turns on automatic sync every 5 minutes.

## Daily use
Just edit and save. Changes on `dev` are committed and pushed automatically while you are signed in
(Windows laptops: by default not while on battery). To release work into `main`, open a pull request
from `dev` on GitHub and merge it once the `test` check is green.

| Task | Command (`python` on Windows, `python3` on Linux) |
|---|---|
| Push now | `python tools/github_sync.py sync` |
| See state and recent log | `python tools/github_sync.py status` |
| Turn automatic sync off | `python tools/github_sync.py stop` |
| Another repository name | `sh push-to-github.sh --repo NAME` |

## Safety
- Commits containing recognised keys/tokens, key files or files over 50 MB are blocked.
- If the repository becomes public, automatic sync stops, so unfinished work is not published unreviewed. Keep it that way: turn sync off
  (`python3 tools/github_sync.py stop`) and use pull requests. `--allow-public` overrides this and is not recommended.
- `conflict` in the log: run `git pull --rebase origin dev`, fix the marked files, `git add -A`, `git rebase --continue`.
- If Windows says `python` is not found, use `%LOCALAPPDATA%\Programs\Python\Python312\python.exe`.
