# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Third-party publishing (admin-approved Ed25519 publisher keys) and app dependencies."""
import base64, io, json, re, secrets, zipfile
from . import util, sigs, gov
from .app import route
from .util import HttpError

pubs = util.Store("publishers")
DIR = util.DATA / "published"


def version(v):
    if not re.fullmatch(r"\d+(\.\d+){0,3}", str(v)):
        raise HttpError(400, f"Bad version: {v}")
    n = [int(x) for x in str(v).split(".")]
    return tuple(n + [0] * (4 - len(n)))


def satisfies(have, want):
    """want is '>=1.2' or an exact version."""
    return version(have) >= version(want[2:]) if want.startswith(">=") else version(have) == version(want)


def packages():
    """filename -> path. Built-in packages win over published ones."""
    found = {f.name: f for f in DIR.glob("*.tpkg")}
    found.update({f.name: f for f in util.PKG_SRC.glob("*.tpkg")})
    return found


def manifest(data):
    return json.loads(zipfile.ZipFile(io.BytesIO(data)).read("manifest.json"))


def signed_by_publisher(name, sums, sig):
    p = pubs.load().get(name)
    if not p or not p["approved"]:
        return False
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        Ed25519PublicKey.from_public_bytes(base64.b64decode(p["key"])).verify(base64.b64decode(sig), sums)
        return True
    except Exception:
        return False


def plan(target, installed):
    """Packages to install, dependencies first. Fails before anything is changed."""
    catalog = {}
    for path in packages().values():
        m = manifest(path.read_bytes())
        if m["id"] not in catalog or version(m["version"]) > version(catalog[m["id"]][0]["version"]):
            catalog[m["id"]] = (m, path)
    order, chosen, stack = [], {}, []

    def visit(m, path):
        if m["id"] in stack:
            raise HttpError(409, "Dependency cycle: " + " > ".join(stack + [m["id"]]))
        if m["id"] in chosen:
            return
        stack.append(m["id"])
        for dep, want in m.get("dependencies", {}).items():
            have = chosen.get(dep) or installed.get(dep, {}).get("version")
            if have and satisfies(have, want):
                continue
            if have and dep in chosen or dep not in catalog or not satisfies(catalog[dep][0]["version"], want):
                raise HttpError(409, f"Cannot satisfy {dep} {want} (needed by {m['id']})")
            visit(*catalog[dep])
        stack.pop()
        chosen[m["id"]] = m["version"]
        order.append(path)

    visit(manifest(target.read_bytes()), target)
    # an upgrade must not break an app that is already installed
    for aid, a in installed.items():
        for dep, want in a["manifest"].get("dependencies", {}).items():
            if aid not in chosen and dep in chosen and not satisfies(chosen[dep], want):
                raise HttpError(409, f"Would break {aid}, which needs {dep} {want}")
    return order


def require_admin(password):
    d = gov.store.load()
    if "hash" not in d or not secrets.compare_digest(gov.digest(str(password), d["salt"]), d["hash"]):
        raise HttpError(403, "Admin password required (set it in Repair & Policy)")


@route("GET", "/api/publish/publishers")
def listing(r):
    return pubs.load()


@route("POST", "/api/publish/register")
def register(r):
    name, key = str(r.body.get("name", "")).strip(), str(r.body.get("key", "")).strip()
    try:
        ok = len(base64.b64decode(key, validate=True)) == 32
    except ValueError:
        ok = False
    if not name or not ok:
        raise HttpError(400, "Need a name and a base64 Ed25519 public key")
    if name in pubs.load():
        raise HttpError(409, "Publisher name is taken")
    pubs.update(lambda d: d.__setitem__(name, {"key": key, "approved": False}))


@route("POST", "/api/publish/approve")
def approve(r):
    require_admin(r.body.get("password"))
    name, yes = r.body.get("name"), r.body.get("approved") is True
    if name not in pubs.load():
        raise HttpError(404, "Unknown publisher")
    pubs.update(lambda d: d[name].__setitem__("approved", yes))
    util.audit("publisher.approval", f"{name}={yes}")


@route("POST", "/api/publish/submit")
def submit(r):
    from . import trust
    data = util.safe(r.body.get("path")).read_bytes()
    m, level, problems, _ = trust.verify_pkg(data)
    if level != "publisher":
        raise HttpError(400, "Must be signed by an approved publisher matching the manifest. " + "; ".join(problems))
    new = version(m["version"])
    for path in packages().values():
        old = manifest(path.read_bytes())
        if old["id"] == m["id"] and (old["publisher"] != m["publisher"] or version(old["version"]) >= new):
            raise HttpError(409, "That app id belongs to someone else, or the version is not newer")
    DIR.mkdir(exist_ok=True)
    (DIR / f"{m['id']}-{m['version']}.tpkg").write_bytes(data)
    util.audit("publisher.submit", f"{m['id']} {m['version']}")
    return {"id": m["id"], "version": m["version"]}
