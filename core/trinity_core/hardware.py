# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Hardware discovery, Adaptive Device Intelligence, live health metrics."""
import os, re, json, shutil, subprocess, time, platform
from pathlib import Path
from .app import route
from . import util


def _read(p, default=""):
    try:
        return Path(p).read_text().strip()
    except OSError:
        return default


def _run(cmd, timeout=5):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def cpu():
    info = _read("/proc/cpuinfo")
    model = re.search(r"model name\s*:\s*(.+)", info)
    flags = re.search(r"flags\s*:\s*(.+)", info)
    fl = set((flags.group(1) if flags else "").split())
    return {"model": model.group(1) if model else platform.processor() or "unknown",
            "arch": platform.machine(), "threads": os.cpu_count(),
            "vendor": (re.search(r"vendor_id\s*:\s*(\S+)", info) or [None, "unknown"])[1],
            "x86_64_ok": platform.machine() in ("x86_64", "AMD64"),
            "features": sorted(f for f in ("avx", "avx2", "aes", "sse4_2", "vmx", "svm", "rdrand", "sha_ni") if f in fl),
            "virtualized": "hypervisor" in fl}


def memory():
    m = {}
    for l in _read("/proc/meminfo").splitlines():
        k, _, v = l.partition(":")
        m[k] = int(v.split()[0]) * 1024 if v.split() else 0
    return {"total": m.get("MemTotal", 0), "available": m.get("MemAvailable", 0),
            "swap_total": m.get("SwapTotal", 0), "swap_free": m.get("SwapFree", 0)}


def disks():
    out = []
    j = _run(["lsblk", "-J", "-b", "-o", "NAME,SIZE,TYPE,MODEL,ROTA,TRAN,MOUNTPOINT,FSTYPE,RM"])
    try:
        for d in json.loads(j)["blockdevices"]:
            if d["type"] not in ("disk",):
                continue
            kind = "NVMe" if d["name"].startswith("nvme") else ("SATA SSD" if d.get("rota") in (False, "0", 0) else "HDD")
            out.append({"name": d["name"], "size": int(d["size"] or 0), "model": (d.get("model") or "").strip(),
                        "kind": kind, "removable": bool(d.get("rm")), "transport": d.get("tran"),
                        "partitions": [{"name": c["name"], "size": int(c["size"] or 0), "fs": c.get("fstype"),
                                        "mount": c.get("mountpoint")} for c in d.get("children", [])]})
    except (ValueError, KeyError):
        pass
    return out


def network():
    out = []
    base = Path("/sys/class/net")
    if not base.exists():
        return out
    for i in sorted(base.iterdir()):
        if i.name == "lo":
            continue
        kind = "wifi" if (i / "wireless").exists() else ("bluetooth" if i.name.startswith("hci") else "ethernet")
        out.append({"name": i.name, "type": kind, "state": _read(i / "operstate"), "mac": _read(i / "address")})
    return out


def battery():
    base = Path("/sys/class/power_supply")
    if not base.exists():
        return None
    for b in base.iterdir():
        if _read(b / "type") == "Battery":
            cap = _read(b / "capacity")
            return {"present": True, "percent": int(cap) if cap.isdigit() else None,
                    "status": _read(b / "status"), "health": _read(b / "technology")}
    return None


def graphics():
    out = []
    for c in Path("/sys/class/drm").glob("card[0-9]") if Path("/sys/class/drm").exists() else []:
        drv = os.path.basename(os.path.realpath(c / "device" / "driver")) if (c / "device" / "driver").exists() else ""
        vend = _read(c / "device" / "vendor")
        name = {"0x8086": "Intel", "0x10de": "NVIDIA", "0x1002": "AMD"}.get(vend, vend or "unknown")
        out.append({"card": c.name, "vendor": name, "driver": drv})
    return out


def drivers_for(gfx, net_):
    """Driver matching: map detected devices to the packages TRINITY installs automatically."""
    pk, notes = [], []
    for g in gfx:
        pk += {"Intel": ["mesa-vulkan-drivers", "intel-media-va-driver"], "AMD": ["mesa-vulkan-drivers", "firmware-amd-graphics"],
               "NVIDIA": ["nvidia-driver (or nouveau fallback)"]}.get(g["vendor"], ["mesa (generic)"])
    if any(n["type"] == "wifi" for n in net_):
        pk += ["wpasupplicant", "firmware-iwlwifi", "firmware-realtek", "firmware-atheros"]
    if any(n["type"] == "bluetooth" for n in net_):
        pk += ["bluez"]
    return sorted(set(pk)), notes


def pci_usb():
    return {"pci": [l for l in _run(["lspci", "-nn"]).splitlines()][:60],
            "usb": [l for l in _run(["lsusb"]).splitlines()][:40]}


def profile_for(inv):
    ram_gb = inv["memory"]["total"] / 2 ** 30
    bat = inv["battery"]
    if bat:
        rec = "battery-saving" if (bat["percent"] or 100) < 25 and bat["status"] == "Discharging" else "quiet"
    else:
        rec = "performance" if ram_gb >= 8 and (inv["cpu"]["threads"] or 1) >= 4 else "quiet"
    return {"recommended": rec,
            "profiles": ["performance", "quiet", "battery-saving", "presentation", "creative-work"],
            "ai_local_models": "7B-class" if ram_gb >= 16 else ("3B-class" if ram_gb >= 6 else "1B-class / cloud only"),
            "app_guidance": ["Video editing: " + ("smooth" if ram_gb >= 8 else "use proxy media"),
                             "3D: " + ("GPU recommended" if not inv["graphics"] else "GPU detected"),
                             f"Suggested max browser tabs kept active: {max(5, int(ram_gb * 6))}"]}


def inventory():
    gfx, net = graphics(), network()
    inv = {"timestamp": util.now(), "hostname": platform.node(),
           "firmware": "UEFI" if Path("/sys/firmware/efi").exists() else "BIOS/legacy",
           "secure_boot": _read("/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c")[-1:] == "\x01",
           "vendor": _read("/sys/class/dmi/id/sys_vendor", "unknown"), "product": _read("/sys/class/dmi/id/product_name", "unknown"),
           "cpu": cpu(), "memory": memory(), "disks": disks(), "network": net, "battery": battery(),
           "graphics": gfx, "kernel": platform.release(), "os": f"TRINITY OS {util.VERSION} ({util.CODENAME})"}
    pk, notes = drivers_for(gfx, net)
    inv["drivers"] = {"matched_packages": pk, "notes": notes}
    inv["adaptive"] = profile_for(inv)
    inv["compatible"] = inv["cpu"]["x86_64_ok"]
    return inv


@route("GET", "/api/hardware")
def api_hw(r):
    inv = inventory()
    if r.q.get("devices"):
        inv["devices"] = pci_usb()
    return inv


def _cpu_times():
    p = _read("/proc/stat").splitlines()[0].split()[1:]
    v = list(map(int, p))
    return sum(v), v[3] + (v[4] if len(v) > 4 else 0)


_last = [None]


@route("GET", "/api/health")
def api_health(r):
    tot, idle = _cpu_times()
    prev = _last[0]
    _last[0] = (tot, idle)
    cpu_pct = 0
    if prev and tot > prev[0]:
        cpu_pct = round(100 * (1 - (idle - prev[1]) / (tot - prev[0])), 1)
    m = memory()
    du = shutil.disk_usage(util.ROOT)
    temps = []
    for z in Path("/sys/class/thermal").glob("thermal_zone*") if Path("/sys/class/thermal").exists() else []:
        t = _read(z / "temp")
        if t.isdigit():
            temps.append(int(t) / 1000)
    la = os.getloadavg()
    return {"cpu_percent": cpu_pct, "load": la, "mem_total": m["total"], "mem_used": m["total"] - m["available"],
            "disk_total": du.total, "disk_used": du.used, "temps": temps, "battery": battery(),
            "uptime": float(_read("/proc/uptime", "0 0").split()[0]), "t": util.now()}


@route("GET", "/api/hardware/report")
def api_hw_report(r):
    from .app import Raw
    inv = inventory()
    inv["devices"] = pci_usb()
    return Raw(json.dumps(inv, indent=2).encode(), "application/json",
               {"Content-Disposition": "attachment; filename=trinity-hardware-report.json"})
