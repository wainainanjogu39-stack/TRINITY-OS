# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Which important PCI devices on this computer have no driver bound."""
from pathlib import Path
from .app import route

KINDS = {"01": "Storage", "02": "Network", "03": "Display", "04": "Sound or video"}


def scan(root=Path("/sys/bus/pci/devices")):
    out = []
    for d in (sorted(root.iterdir()) if root.is_dir() else []):
        try:
            kind = KINDS.get((d / "class").read_text()[2:4])
            if kind:
                ident = (d / "vendor").read_text().strip()[2:] + ":" + (d / "device").read_text().strip()[2:]
                out.append({"kind": kind, "id": ident, "driver": (d / "driver").exists()})
        except OSError:
            pass
    return out


@route("GET", "/api/shield/hardware")
def hardware(r):
    devices = scan()
    missing = [d for d in devices if not d["driver"]]
    text = ("Hardware could not be checked on this system." if not devices else
            "These may not work: " + ", ".join(f"{d['kind']} ({d['id']})" for d in missing) if missing else
            f"All {len(devices)} main internal devices have a driver.")
    return {"message": text, "devices": devices,
            "limitations": "Internal PCI devices only; a driver being present does not prove the device works"}
