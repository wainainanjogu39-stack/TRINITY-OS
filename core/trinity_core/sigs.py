# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Ed25519 signature verification for update packages, threat definitions and store packages."""
import base64
from pathlib import Path
KEYDIR = Path(__file__).resolve().parent / "keys"


def _pub(name="release"):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    return Ed25519PublicKey.from_public_bytes(base64.b64decode((KEYDIR / f"{name}.pub").read_text().strip()))


def verify(data: bytes, sig_b64: str, key="release") -> bool:
    try:
        _pub(key).verify(base64.b64decode(sig_b64), data)
        return True
    except Exception:
        return False


def sign(data: bytes, privkey_path) -> str:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = Ed25519PrivateKey.from_private_bytes(base64.b64decode(Path(privkey_path).read_text().strip()))
    return base64.b64encode(k.sign(data)).decode()
