#!/bin/sh
# TRINITY / Debian / Ubuntu. Needs: python3 python3-cryptography python3-pypdf
cd "$(dirname "$0")" && exec python3 tools/try_local.py
