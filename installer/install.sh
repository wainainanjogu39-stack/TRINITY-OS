#!/usr/bin/env bash
# TRINITY OS - automatic installer. Fully unattended:  sudo ./install.sh
# Options: --root DIR (stage into DIR, no systemd/apt: used by the ISO builder & tests)
#          --prefix DIR (default /opt/trinity)  --user NAME  --no-deps  --no-session  --no-start  --lan
set -euo pipefail
SRC="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
ROOT=""; PREFIX="/opt/trinity"; TUSER=""; DEPS=1; SESSION=1; START=1; LAN=0
while [ $# -gt 0 ]; do case "$1" in
  --root) ROOT="$2"; shift;; --prefix) PREFIX="$2"; shift;; --user) TUSER="$2"; shift;;
  --no-deps) DEPS=0;; --no-session) SESSION=0;; --no-start) START=0;; --lan) LAN=1;; -y|--yes) ;;
  -h|--help) sed -n 2,5p "$0"; exit 0;; *) echo "unknown option $1"; exit 2;; esac; shift; done
say() { printf '\033[36m[TRINITY]\033[0m %s\n' "$*"; }
STAGED=0; [ -n "$ROOT" ] && STAGED=1
if [ $STAGED = 0 ] && [ "$(id -u)" != 0 ]; then say "Needs root - re-running with sudo"; exec sudo -E "$0" "$@"; fi
R="$ROOT"; mkdir -p "$R/"
VERSION=$(python3 -c "import json,sys;print(json.load(open('$SRC/VERSION.json'))['version'])" 2>/dev/null || grep -o '"[0-9][^"]*"' "$SRC/core/trinity_core/util.py" | head -1 | tr -d '"')
say "Installing TRINITY OS $VERSION to $R$PREFIX"

# 1. dependencies (automatic) -----------------------------------------------------------------
if [ $DEPS = 1 ] && [ $STAGED = 0 ]; then
  if command -v apt-get >/dev/null; then export DEBIAN_FRONTEND=noninteractive
    say "Installing dependencies (apt)"; apt-get update -qq || true
    apt-get install -y -qq python3 python3-cryptography python3-pypdf curl ca-certificates cage xwayland nftables >/dev/null 2>&1 || apt-get install -y -qq python3 python3-cryptography curl >/dev/null || say "WARNING: some packages failed"
    apt-get install -y -qq bubblewrap >/dev/null 2>&1 || say "WARNING: bubblewrap missing, Safe Experiment Mode disabled"
    command -v chromium >/dev/null || apt-get install -y -qq chromium >/dev/null 2>&1 || apt-get install -y -qq chromium-browser >/dev/null 2>&1 || say "No Chromium available - run: trinity install-engine browser"
  elif command -v dnf >/dev/null; then dnf install -y -q python3 python3-cryptography python3-pypdf curl chromium cage nftables || true
  elif command -v pacman >/dev/null; then pacman -S --noconfirm --needed python python-cryptography python-pypdf curl chromium cage nftables || true
  else say "Unknown package manager: install python3, cryptography, pypdf and chromium yourself"; fi
fi
python3 -c "import sys; assert sys.version_info>=(3,9)" || { echo "Python 3.9+ required"; exit 1; }
python3 -c "import cryptography" 2>/dev/null || say "WARNING: python 'cryptography' missing - encryption features disabled until installed"

# 2. files -------------------------------------------------------------------------------------
V="$R$PREFIX/versions/$VERSION"; rm -rf "$V.tmp"; mkdir -p "$V.tmp"
for d in core desktop definitions packages docs; do [ -d "$SRC/$d" ] && cp -a "$SRC/$d" "$V.tmp/"; done
mkdir -p "$V.tmp/bin"; cp -a "$SRC/installer/bin/." "$V.tmp/bin/"; [ -f "$SRC/VERSION.json" ] && cp "$SRC/VERSION.json" "$V.tmp/"
find "$V.tmp" -name __pycache__ -type d -prune -exec rm -rf {} +
rm -rf "$V"; mv "$V.tmp" "$V"; ln -sfn "$V" "$R$PREFIX/current.new"; mv -Tf "$R$PREFIX/current.new" "$R$PREFIX/current"
mkdir -p "$R/usr/local/bin"; ln -sfn "$PREFIX/current/bin/trinity" "$R/usr/local/bin/trinity"
mkdir -p "$R/usr/share/applications"; cp "$SRC/installer/trinity.desktop" "$R/usr/share/applications/"

# 3. user & config -----------------------------------------------------------------------------
if [ -z "$TUSER" ]; then TUSER="${SUDO_USER:-}"; [ "$TUSER" = root ] && TUSER=""
  [ -z "$TUSER" ] && TUSER=$(awk -F: '$3>=1000 && $3<60000 && $7 !~ /nologin|false/ {print $1; exit}' /etc/passwd 2>/dev/null || true)
  [ -z "$TUSER" ] && TUSER="trinity"; fi
if [ $STAGED = 0 ] && ! id "$TUSER" >/dev/null 2>&1; then say "Creating user '$TUSER' (you set the password in the first-run wizard)"; useradd -m -s /bin/bash -G video,audio,input,render "$TUSER" 2>/dev/null || useradd -m -s /bin/bash "$TUSER"; passwd -l "$TUSER" >/dev/null; fi
mkdir -p "$R/etc/trinity"; { echo "# TRINITY environment"; echo "TRINITY_PORT=7777"; [ $LAN = 1 ] && echo "TRINITY_LAN=1"; } > "$R/etc/trinity/trinity.env"
[ $STAGED = 0 ] && chown -R "$TUSER": "$R$PREFIX/versions" 2>/dev/null || true   # lets the user-run updater write versions/

# 4. services (automatic start & boot) ---------------------------------------------------------
UD="$R/etc/systemd/system"; mkdir -p "$UD"
for u in trinity-core trinity-session; do sed -e "s|@USER@|$TUSER|g" -e "s|@INSTALL@|$PREFIX|g" "$SRC/installer/systemd/$u.service" > "$UD/$u.service"; done
if [ $STAGED = 0 ] && command -v systemctl >/dev/null && [ -d /run/systemd/system ]; then
  systemctl daemon-reload; systemctl enable trinity-core >/dev/null 2>&1
  if [ $SESSION = 1 ] && command -v cage >/dev/null && command -v chromium >/dev/null; then systemctl disable getty@tty1 >/dev/null 2>&1 || true; systemctl enable trinity-session >/dev/null 2>&1; systemctl set-default graphical.target >/dev/null 2>&1 || true; say "Desktop session will start automatically at boot"; fi
  [ $START = 1 ] && { systemctl restart trinity-core; say "TRINITY Core started"; }
elif [ $STAGED = 1 ]; then
  mkdir -p "$UD/multi-user.target.wants" "$UD/graphical.target.wants"; ln -sfn ../trinity-core.service "$UD/multi-user.target.wants/trinity-core.service"
  [ $SESSION = 1 ] && ln -sfn ../trinity-session.service "$UD/graphical.target.wants/trinity-session.service"
else say "No systemd here - start manually with: trinity start && trinity desktop"; fi
say "Done. Reboot, or run:  trinity desktop"
