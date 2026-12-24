#!/bin/sh
# TRINITY / Debian / Ubuntu: one command sets up GitHub and automatic sync.
set -e
cd "$(dirname "$0")"
if ! command -v git >/dev/null || ! command -v gh >/dev/null || ! command -v python3 >/dev/null; then
  command -v apt-get >/dev/null || { echo "Please install git, gh and python3."; exit 1; }
  sudo apt-get update && sudo apt-get install -y git gh python3
fi
exec python3 tools/github_sync.py setup "$@"
