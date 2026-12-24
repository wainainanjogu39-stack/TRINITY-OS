# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Personal information: notes, tasks, calendar (+ICS, recurrence, reminders), contacts, mail (IMAP/SMTP),
and TRINITY WEB services (sanitising page proxy, password vault, Web Guard integration)."""
import os, re, json, time, email, email.utils, imaplib, smtplib, ssl, secrets, hashlib, base64, socket, ipaddress, shutil, subprocess, html
from email.message import EmailMessage
from email.header import decode_header, make_header
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
import urllib.request
import calendar, datetime, zoneinfo, csv, io, quopri
from cryptography.fernet import Fernet, InvalidToken
from .app import route, Raw
from . import util, rrule
from .util import Collection, Store, HttpError, audit, notify, now

COLLS = {n: Collection(n) for n in ("notes", "tasks", "events", "contacts", "bookmarks", "history", "reading")}


def _coll(name):
    if name not in COLLS:
        raise HttpError(404, "unknown collection")
    return COLLS[name]


@route("GET", "/api/c/<name>")
def c_list(r):
    items = _coll(r.params["name"]).all()
    if r.params["name"] == "history":
        items = items[-500:]
    return items


@route("POST", "/api/c/<name>")
def c_save(r):
    c = _coll(r.params["name"])
    b = dict(r.body)
    keys = {"tasks": ("due",), "events": ("start", "end", "until")}.get(r.params["name"], ())
    if any(b.get(k) is not None and not _num(b[k]) for k in keys):
        raise HttpError(400, "dates must be numbers (Unix time)")
    from . import knowledge
    knowledge.touch()
    old = c.get(b["id"]) if b.get("id") else None
    if old and r.params["name"] == "events" and (old.get("rrule") or old.get("tz")):
        if b.get("repeat", old.get("repeat")) != old.get("repeat"):
            b.update(rrule=None, tz=None)
        elif _num(b.get("start")) and time.localtime(b["start"])[:3] != time.localtime(old["start"])[:3]:
            b.update(rrule=None)
    if old:
        return c.update(b["id"], b)
    return c.add(b)


@route("POST", "/api/c/<name>/delete")
def c_del(r):
    from . import knowledge
    knowledge.touch()
    if r.body.get("all"):
        _coll(r.params["name"]).s.save({"items": []})
        return {"ok": True}
    return {"ok": _coll(r.params["name"]).delete(r.body["id"])}


# ----------------------------------------------- calendar ---------------------------------------------
def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def occurrences(ev, t0, t1):
    """Occurrences overlapping [t0, t1]. Repeats keep local wall-clock time; missing dates (31st, 29 Feb) are skipped."""
    rep, s = ev.get("repeat", "none"), ev.get("start", 0)
    if not _num(s):
        return []
    end = ev.get("end")
    dur = end - s if _num(end) and end >= s else 3600
    if rep not in ("daily", "weekly", "monthly", "yearly"):
        return [{**ev, "occ": s}] if s <= t1 and s + dur >= t0 else []
    if ev.get("rrule") or ev.get("tz"):
        return _ruled(ev, rep, s, dur, t0, t1)
    lt = time.localtime(s)
    iv = max(1, int(ev.get("interval") or 1))
    count, until = ev.get("count"), ev.get("until")
    last = min(t1, until) if _num(until) else t1
    skip = set(ev.get("exdates") or [])
    k = 0
    if rep in ("daily", "weekly") and not count:          # jump close to the window
        k = max(0, int((t0 - dur - s) // (86400 * iv * (7 if rep == "weekly" else 1))) - 1)
    out, seen = [], 0
    for k in range(k, k + 5000):
        y, m, d = lt.tm_year, lt.tm_mon, lt.tm_mday
        if rep in ("daily", "weekly"):
            d += k * iv * (7 if rep == "weekly" else 1)
        elif rep == "monthly":
            y, m = y + (m - 1 + k * iv) // 12, (m - 1 + k * iv) % 12 + 1
        else:
            y += k * iv
        try:
            t = time.mktime((y, m, d, lt.tm_hour, lt.tm_min, lt.tm_sec, 0, 0, -1))
        except (OverflowError, ValueError):
            break
        if rep in ("monthly", "yearly") and time.localtime(t).tm_mday != lt.tm_mday:
            if t > last:
                break
            continue
        if t > last or (count and seen >= count):
            break
        seen += 1
        if t + dur >= t0 and t not in skip:
            out.append({**ev, "occ": t, "end": t + dur})
    return out


def _zone(name):
    try:
        return zoneinfo.ZoneInfo(name.strip('"')) if name else None
    except (KeyError, ValueError, OSError):
        return None


def _wall(t, zone):
    return datetime.datetime.fromtimestamp(t, zone).replace(tzinfo=None)


def _stamp(wall, zone):
    return wall.replace(tzinfo=zone).timestamp() if zone else time.mktime(wall.timetuple())


def _ruled(ev, rep, s, dur, t0, t1):
    """Repeats that need a full rule, or that follow another time zone's daylight saving."""
    zone, count, until = _zone(ev.get("tz")), ev.get("count"), ev.get("until")
    last = min(t1, until) if _num(until) else t1
    skip, out = set(ev.get("exdates") or []), []
    walls = rrule.walls(_wall(s, zone), ev.get("rrule") or "FREQ=" + rep.upper(), max(1, int(ev.get("interval") or 1)), _wall(last, zone))
    for seen, wall in enumerate(walls):
        t = _stamp(wall, zone)
        if t > last or (count and seen >= count):
            break
        if t + dur >= t0 and t not in skip:
            out.append({**ev, "occ": t, "end": t + dur})
    return out


@route("GET", "/api/calendar/range")
def cal_range(r):
    t0, t1 = float(r.q["from"]), float(r.q["to"])
    out = []
    for ev in COLLS["events"].all():
        out += occurrences(ev, t0, t1)
    for t in COLLS["tasks"].all():
        if _num(t.get("due")) and not t.get("done") and t0 <= t["due"] <= t1:
            out.append({"id": t["id"], "title": "☐ " + t["title"], "occ": t["due"], "start": t["due"], "end": t["due"] + 1800, "task": True})
    return sorted(out, key=lambda x: x["occ"])


def _ics_dt(t):
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(t))


def _ics_text(v):
    return str(v or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _ics_untext(v):
    return re.sub(r"\\(.)", lambda m: "\n" if m[1] in "nN" else m[1], v)


@route("GET", "/api/calendar/export")
def cal_export(r):
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TRINITY OS//Calendar//EN"]
    for e in COLLS["events"].all():
        rr = {"daily": "DAILY", "weekly": "WEEKLY", "monthly": "MONTHLY", "yearly": "YEARLY"}.get(e.get("repeat"))
        # repeating events use floating local time so they do not shift at daylight saving
        zone, tzp = _zone(e.get("tz")) if rr else None, ""
        dt = (lambda t: time.strftime("%Y%m%dT%H%M%S", time.localtime(t))) if rr else _ics_dt
        if zone and e["tz"] == "UTC":
            dt = _ics_dt
        elif zone:
            dt, tzp = (lambda t, z=zone: _wall(t, z).strftime("%Y%m%dT%H%M%S")), ";TZID=" + e["tz"]
        L += ["BEGIN:VEVENT", f"UID:{e.get('uid') or e['id'] + '@trinity'}", f"DTSTAMP:{_ics_dt(now())}", f"DTSTART{tzp}:{dt(e['start'])}",
              f"DTEND{tzp}:{dt(e.get('end') or e['start'] + 3600)}", "SUMMARY:" + _ics_text(e.get("title")),
              "DESCRIPTION:" + _ics_text(e.get("notes")), "LOCATION:" + _ics_text(e.get("location"))]
        if rr:
            L.append("RRULE:" + (e.get("rrule") or "FREQ=" + rr) + (f";INTERVAL={e['interval']}" if (e.get("interval") or 1) > 1 else "")
                     + (f";COUNT={e['count']}" if e.get("count") else f";UNTIL={(_ics_dt if tzp else dt)(e['until'])}" if e.get("until") else ""))
            if e.get("exdates"):
                L.append(f"EXDATE{tzp}:" + ",".join(dt(x) for x in e["exdates"]))
        L.append("END:VEVENT")
    L.append("END:VCALENDAR")
    return Raw("\r\n".join(L).encode(), "text/calendar", {"Content-Disposition": "attachment; filename=trinity-calendar.ics"})


def _parse_ics_dt(v, tzid=None):
    v = v.strip()
    for f in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            tt = time.strptime(v, f)
        except ValueError:
            continue
        if f.endswith("Z"):
            return calendar.timegm(tt)
        if tzid:
            try:
                return datetime.datetime(*tt[:6], tzinfo=zoneinfo.ZoneInfo(tzid.strip('"'))).timestamp()
            except (KeyError, ValueError, OSError):
                pass
        return time.mktime(tt[:8] + (-1,))
    return None


def _known_zone(z):
    try:
        zoneinfo.ZoneInfo(z.strip('"'))
        return True
    except (KeyError, ValueError, OSError):
        return False


@route("POST", "/api/calendar/import")
def cal_import(r):
    txt = re.sub(r"\r?\n[ \t]", "", r.body["ics"]).replace("\r\n", "\n")
    have = {e.get("uid") or e["id"] + "@trinity": e["id"] for e in COLLS["events"].all()}
    n = updated = skipped = simplified = 0
    blocks = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", txt, re.S)
    for blk in sorted(blocks, key=lambda b: "\nRECURRENCE-ID" in b):        # series before their changed dates
        blk = re.sub(r"BEGIN:VALARM.*?END:VALARM", "", blk, flags=re.S)
        f, tz, ex = {}, {}, []
        for line in blk.strip().splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            name = k.split(";")[0].upper()
            z = re.search(r"TZID=([^;:]+)", k)
            f[name], tz[name] = v, z[1].strip('"') if z else None
            if name == "EXDATE":
                ex += [_parse_ics_dt(x, tz[name]) for x in v.split(",")]
        s = _parse_ics_dt(f.get("DTSTART", ""), tz.get("DTSTART"))
        if s is None:
            skipped += 1
            continue
        title = _ics_untext(f.get("SUMMARY", "Event"))
        uid = f.get("UID") or "import-" + hashlib.sha256(f"{title}|{f['DTSTART']}".encode()).hexdigest()[:20]
        rid = _parse_ics_dt(f.get("RECURRENCE-ID", ""), tz.get("RECURRENCE-ID"))
        if rid is not None:                       # one moved or cancelled date of a series
            master = COLLS["events"].get(have.get(uid))
            if master:
                COLLS["events"].update(master["id"], {"exdates": sorted(set(master.get("exdates") or []) | {rid})})
            uid += "#" + f["RECURRENCE-ID"].strip()
        if f.get("STATUS", "").strip().upper() == "CANCELLED":
            if uid in have:
                COLLS["events"].delete(have.pop(uid))
            continue
        allday = len(f["DTSTART"].strip()) == 8
        end = _parse_ics_dt(f.get("DTEND", ""), tz.get("DTEND"))
        if allday:
            end = (end or s + 86400) - 1
        rule = dict(p.split("=", 1) for p in f.get("RRULE", "").strip().split(";") if "=" in p)
        rep = rule.get("FREQ", "none").lower() if rid is None else "none"
        odd = bool(tz.get("DTSTART")) and not _zone(tz["DTSTART"])
        ev = {"uid": uid, "title": title, "start": s, "end": end if end is not None else s + 3600,
              "notes": _ics_untext(f.get("DESCRIPTION", "")), "location": _ics_untext(f.get("LOCATION", "")),
              "repeat": "none", "rrule": None, "tz": None, "interval": 1, "count": None, "until": None, "exdates": []}
        if rep != "none":
            core = ";".join(f"{k}={v}" for k, v in rule.items() if k not in ("INTERVAL", "COUNT", "UNTIL"))
            try:
                rrule.parse(core)
                ev["repeat"] = rep
                if set(rule) & {"BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS"}:
                    ev["rrule"] = core
                ev["tz"] = "UTC" if f["DTSTART"].strip().endswith("Z") else tz["DTSTART"] if _zone(tz.get("DTSTART")) else None
                ev["interval"] = max(1, int(rule.get("INTERVAL", 1)))
                ev["count"] = int(rule["COUNT"]) if "COUNT" in rule else None
                u = _parse_ics_dt(rule.get("UNTIL", ""), tz.get("DTSTART"))
                if u is not None:
                    ev["until"] = u + 86399 if len(rule["UNTIL"].strip()) == 8 else u
                ev["exdates"] = [x for x in ex if x is not None]
            except ValueError:                    # keep the first date rather than invent others
                ev["repeat"], odd = "none", True
        simplified += odd
        if uid in have:
            COLLS["events"].update(have[uid], ev)
            updated += 1
        else:
            have[uid] = COLLS["events"].add(ev)["id"]
        n += 1
    return {"imported": n, "updated": updated, "skipped": skipped, "simplified": simplified}


# ---------------------------------------------- contacts ----------------------------------------------
def _vcards(text):
    text = re.sub(r"\r?\n[ \t]", "", text.replace("\r\n", "\n"))
    text = re.sub(r"(ENCODING=QUOTED-PRINTABLE[^\n]*?)=\n", r"\1", text, flags=re.I)
    while re.search(r"QUOTED-PRINTABLE[^\n]*=\n", text, re.I):
        text = re.sub(r"(QUOTED-PRINTABLE[^\n]*)=\n", r"\1", text, flags=re.I)
    for card in re.findall(r"BEGIN:VCARD(.*?)END:VCARD", text, re.S | re.I):
        f = {}
        for line in card.strip().split("\n"):
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            if "QUOTED-PRINTABLE" in k.upper():
                v = quopri.decodestring(v).decode("utf-8", "replace")
            f.setdefault(k.split(";")[0].split(".")[-1].upper(), v)
        parts = f.get("N", "").split(";") + ["", ""]
        yield {"name": _ics_untext(f.get("FN") or f"{parts[1]} {parts[0]}".strip()), "email": f.get("EMAIL", "").strip(),
               "phone": f.get("TEL", "").strip(), "org": _ics_untext(f.get("ORG", "").rstrip(";"))}


def _csv_cards(text):
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        g = lambda *names: next((row[n].strip() for n in names if row.get(n)), "")
        yield {"name": g("Name", "Full Name", "Display Name") or f"{g('First Name', 'Given Name')} {g('Last Name', 'Family Name')}".strip(),
               "email": g("E-mail 1 - Value", "Email", "E-mail Address", "Email Address", "E-mail").split(" ::: ")[0],
               "phone": g("Phone 1 - Value", "Phone", "Mobile Phone").split(" ::: ")[0],
               "org": g("Organization Name", "Organization 1 - Name", "Company", "Organization")}


@route("POST", "/api/contacts/import")
def contacts_import(r):
    text = str(r.body.get("data", ""))
    key = lambda c: ((c.get("email") or "").lower(), "" if c.get("email") else (c.get("name") or "").lower(), "" if c.get("email") else c.get("phone", ""))
    have = {key(c) for c in COLLS["contacts"].all()}
    n = skipped = 0
    for c in (_vcards if "BEGIN:VCARD" in text.upper() else _csv_cards)(text):
        c["name"] = c["name"] or c["email"] or c["phone"]
        if not c["name"] or key(c) in have:
            skipped += 1
            continue
        have.add(key(c))
        COLLS["contacts"].add(c)
        n += 1
    from . import knowledge
    knowledge.touch()
    return {"imported": n, "skipped": skipped}


_notified = set()


def tick():
    """Reminders for events and tasks."""
    t = now()
    for ev in COLLS["events"].all():
        rm = ev.get("reminder_min", 10) * 60
        for o in occurrences(ev, t, t + 86400):
            key = (ev["id"], o["occ"])
            if key not in _notified and o["occ"] - rm <= t <= o["occ"] + 60:
                _notified.add(key)
                notify("📅 " + ev["title"], time.strftime("Starts %H:%M", time.localtime(o["occ"])) + (f" · {ev['location']}" if ev.get("location") else ""), "info", "calendar",
                       [{"label": "Join", "url": ev["link"]}] if ev.get("link") else [])
    for tk in COLLS["tasks"].all():
        if _num(tk.get("due")) and not tk.get("done") and tk.get("remind", True) and ("t", tk["id"], tk["due"]) not in _notified and tk["due"] - 600 <= t <= tk["due"] + 3600:
            _notified.add(("t", tk["id"], tk["due"]))
            notify("☐ Task due: " + tk["title"], "", "warn", "tasks")


# ------------------------------------------------- mail -------------------------------------------------
mailcfg = Store("mail", {"accounts": [], "rules": [], "signature": ""})


def _fernet():
    """Key kept outside stores/, so snapshots, exports and synced settings never carry it."""
    p = util.DATA / "mail.key"
    try:
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(Fernet.generate_key())
    except FileExistsError:
        pass
    return Fernet(p.read_bytes())


def _seal_passwords():
    def f(d):
        for a in d["accounts"]:
            if "password" in a:
                a["password_enc"] = _fernet().encrypt(a.pop("password").encode()).decode()
    if any("password" in a for a in mailcfg.load()["accounts"]):
        mailcfg.update(f)


@route("GET", "/api/mail/accounts")
def mail_accounts(r):
    _seal_passwords()
    d = mailcfg.load()
    return {"accounts": [{k: v for k, v in a.items() if k not in ("password", "password_enc")} for a in d["accounts"]], "rules": d["rules"], "signature": d["signature"]}


@route("POST", "/api/mail/accounts")
def mail_account_add(r):
    b = r.body
    if b.get("remove"):
        mailcfg.update(lambda d: d.__setitem__("accounts", [a for a in d["accounts"] if a["id"] != b["remove"]]))
        return mail_accounts(r)
    if "rules" in b or "signature" in b:
        mailcfg.update(lambda d: d.update({k: b[k] for k in ("rules", "signature") if k in b}))
        return mail_accounts(r)
    # sensible provider presets for one-click setup
    host = b["email"].split("@")[1].lower()
    preset = {"gmail.com": ("imap.gmail.com", "smtp.gmail.com", 587), "outlook.com": ("outlook.office365.com", "smtp.office365.com", 587),
              "hotmail.com": ("outlook.office365.com", "smtp.office365.com", 587), "yahoo.com": ("imap.mail.yahoo.com", "smtp.mail.yahoo.com", 587),
              "icloud.com": ("imap.mail.me.com", "smtp.mail.me.com", 587)}.get(host, (f"imap.{host}", f"smtp.{host}", 587))
    a = {"id": secrets.token_hex(3), "email": b["email"], "user": b.get("user") or b["email"], "password": b["password"],
         "imap": b.get("imap") or preset[0], "smtp": b.get("smtp") or preset[1], "smtp_port": int(b.get("smtp_port") or preset[2]), "name": b.get("name", "")}
    mailcfg.update(lambda d: d["accounts"].append(a))
    _seal_passwords()
    return mail_accounts(r)


def _acct(aid=None):
    _seal_passwords()
    accs = mailcfg.load()["accounts"]
    a = next((x for x in accs if x["id"] == aid), accs[0] if accs and not aid else None)
    if not a:
        raise HttpError(400, "No mail account configured")
    try:
        return {**a, "password": _fernet().decrypt(a["password_enc"].encode()).decode()}
    except (InvalidToken, KeyError, ValueError):
        raise HttpError(400, "Saved mail password cannot be read on this device. Remove the account and add it again.")


def _imap(a):
    m = imaplib.IMAP4_SSL(a["imap"], 993, timeout=20, ssl_context=ssl.create_default_context())
    m.login(a["user"], a["password"])
    return m


def _decode(data, charset):
    try:
        return (data or b"").decode(charset or "utf-8", "replace")
    except (LookupError, ValueError):
        return (data or b"").decode("utf-8", "replace")


def _dh(v):
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:                         # hostile or broken header: show it undecoded
        return str(v or "")


def _date(v):
    try:
        return email.utils.parsedate_to_datetime(v).timestamp()
    except Exception:
        return 0


@route("GET", "/api/mail/folders")
def mail_folders(r):
    m = _imap(_acct(r.q.get("account")))
    try:
        t, d = m.list()
        return [re.search(r'"([^"]*)"\s*$|(\S+)\s*$', x.decode()).group(0).strip('"') for x in d]
    finally:
        m.logout()


@route("GET", "/api/mail/list")
def mail_list(r):
    a = _acct(r.q.get("account"))
    m = _imap(a)
    try:
        m.select(f'"{r.q.get("folder", "INBOX")}"', readonly=True)
        crit = r.q.get("search")
        t, d = m.uid("SEARCH", None, *(["TEXT", f'"{crit}"'] if crit else ["ALL"]))
        uids = d[0].split()[-int(r.q.get("n", 40)):][::-1]
        out = []
        rules = mailcfg.load()["rules"]
        for u in uids:
            try:
                t, data = m.uid("FETCH", u, "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                msg = email.message_from_bytes(data[0][1])
                item = {"uid": u.decode(), "from": _dh(msg["From"]), "subject": _dh(msg["Subject"]), "date": _date(msg["Date"]),
                        "unread": b"\\Seen" not in data[0][0]}
                item["labels"] = [x["label"] for x in rules if x["match"].lower() in (item["from"] + item["subject"]).lower()]
                out.append(item)
            except Exception as e:            # one bad message must not hide the others
                out.append({"uid": u.decode(), "from": "(unreadable)", "subject": "(this message could not be parsed)", "date": 0, "unread": False, "labels": []})
                audit("mail.parse_error", repr(e), "mail")
        return out
    finally:
        m.logout()


@route("GET", "/api/mail/get")
def mail_get(r):
    a = _acct(r.q.get("account"))
    m = _imap(a)
    try:
        m.select(f'"{r.q.get("folder", "INBOX")}"')
        t, d = m.uid("FETCH", r.q["uid"], "(RFC822)")
        msg = email.message_from_bytes(d[0][1])
        body, htmlb, atts = "", "", []
        for part in msg.walk():
            ct = part.get_content_type()
            if part.get_filename():
                atts.append({"name": _dh(part.get_filename()), "size": len(part.get_payload(decode=True) or b""), "type": ct})
            elif ct == "text/plain" and not body:
                body = _decode(part.get_payload(decode=True), part.get_content_charset())
            elif ct == "text/html" and not htmlb:
                htmlb = _decode(part.get_payload(decode=True), part.get_content_charset())
        return {"from": _dh(msg["From"]), "to": _dh(msg["To"]), "reply_to": _dh(msg["Reply-To"] or msg["From"]), "subject": _dh(msg["Subject"]), "date": msg["Date"], "text": body,
                "html": sanitize_html(htmlb, "") if htmlb else "", "attachments": atts}
    finally:
        m.logout()


@route("POST", "/api/mail/attachment")
def mail_attachment(r):
    """Save one attachment to Downloads, then scan it; anything flagged is quarantined."""
    from . import sentinel
    m = _imap(_acct(r.body.get("account")))
    try:
        m.select(f'"{r.body.get("folder", "INBOX")}"', readonly=True)
        t, d = m.uid("FETCH", str(int(r.body["uid"])), "(RFC822)")
        parts = [p for p in email.message_from_bytes(d[0][1]).walk() if p.get_filename()]
    finally:
        m.logout()
    i = int(r.body["index"])
    if not 0 <= i < len(parts):
        raise HttpError(404, "no such attachment")
    data = parts[i].get_payload(decode=True)
    if data is None:
        raise HttpError(400, "this attachment type cannot be saved")
    name = re.sub(r'[\x00-\x1f/\\:]', "_", _dh(parts[i].get_filename())).lstrip(". ")[-120:] or "attachment"
    dst = util.safe("Downloads/" + name)
    dst.parent.mkdir(parents=True, exist_ok=True)
    n = 1
    while dst.exists():
        dst = util.safe(f"Downloads/{Path(name).stem} ({n}){Path(name).suffix}")
        n += 1
    dst.write_bytes(data)
    found = sentinel.scan_file(dst)
    if found:
        sentinel.quarantine(dst, found)
    audit("mail.attachment", {"name": name, "quarantined": bool(found)}, "mail")
    return {"path": util.rel(dst), "quarantined": bool(found)}


def send_mail(to, subject, body, account=None, attachments=None):
    a = _acct(account)
    msg = EmailMessage()
    msg["From"] = email.utils.formataddr((a.get("name", ""), a["email"]))
    msg["To"], msg["Subject"] = to, subject
    msg.set_content(body + ("\n\n-- \n" + mailcfg.load()["signature"] if mailcfg.load()["signature"] else ""))
    for p in attachments or []:
        pth = util.safe(p)
        msg.add_attachment(pth.read_bytes(), maintype="application", subtype="octet-stream", filename=pth.name)
    with smtplib.SMTP(a["smtp"], a["smtp_port"], timeout=25) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(a["user"], a["password"])
        s.send_message(msg)
    audit("mail.send", {"to": to, "subject": subject}, "mail")


@route("POST", "/api/mail/send")
def mail_send(r):
    send_mail(r.body["to"], r.body["subject"], r.body.get("body", ""), r.body.get("account"), r.body.get("attachments"))
    return {"ok": True}


# ------------------------------------------- TRINITY WEB services -------------------------------------
ALLOW = {"p", "div", "span", "a", "img", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "table", "thead", "tbody", "tr", "td", "th", "br", "hr", "pre", "code",
         "blockquote", "b", "strong", "i", "em", "u", "small", "sub", "sup", "section", "article", "header", "footer", "nav", "main", "aside", "figure", "figcaption",
         "dl", "dt", "dd", "title", "html", "body", "head", "meta", "style", "button", "label", "form", "input"}
VOID = {"br", "hr", "img", "meta", "input"}


class Sani(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.out, self.base, self.skip, self.title = [], base, 0, ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "iframe", "object", "noscript", "svg", "canvas", "template"):
            self.skip += 1
            return
        if self.skip or tag not in ALLOW or tag in ("head", "meta", "html", "body", "form", "input", "button", "label"):
            if tag == "title":
                self.in_title = True
            return
        a = []
        for k, v in attrs:
            v = v or ""
            if k.startswith("on") or k in ("srcset", "style", "formaction", "action"):
                continue
            if k == "href":
                u = urljoin(self.base, v)
                if urlparse(u).scheme in ("http", "https"):
                    a.append(f'href="#" data-href="{html.escape(u, True)}"')
                continue
            if k == "src" and tag == "img":
                u = urljoin(self.base, v)
                if urlparse(u).scheme in ("http", "https", "data"):
                    a.append(f'src="{html.escape(u, True)}" loading="lazy" referrerpolicy="no-referrer"')
                continue
            if k in ("alt", "title", "colspan", "rowspan", "width", "height", "class", "id"):
                a.append(f'{k}="{html.escape(v, True)}"')
        self.out.append(f"<{tag}{' ' + ' '.join(a) if a else ''}>")

    def handle_endtag(self, tag):
        if tag in ("script", "iframe", "object", "noscript", "svg", "canvas", "template"):
            self.skip = max(0, self.skip - 1)
            return
        if tag == "title":
            self.in_title = False
        if not self.skip and tag in ALLOW and tag not in VOID and tag not in ("head", "meta", "html", "body", "form", "input", "button", "label"):
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.out.append(html.escape(data))


def sanitize_html(src, base):
    s = Sani(base)
    s.feed(src)
    return "".join(s.out)


def _public(host):
    for fam, *_x, sa in socket.getaddrinfo(host, None):
        ip = ipaddress.ip_address(sa[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


@route("GET", "/api/web/fetch")
def web_fetch(r):
    """Fetch a page for the sandboxed reader view. SSRF-safe: public hosts only, redirects re-checked, size/time capped."""
    from . import sentinel
    url = r.q["url"]
    if "://" not in url:
        url = "https://" + url
    pu = urlparse(url)
    if pu.scheme not in ("http", "https") or not pu.hostname:
        raise HttpError(403, "blocked: only http(s) addresses can be opened in the reader")
    try:
        ip = ipaddress.ip_address(pu.hostname)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise HttpError(403, "blocked: only public web addresses can be opened in the reader")
    except ValueError:
        if pu.hostname in ("localhost",) or pu.hostname.endswith(".local") or pu.hostname.endswith(".internal"):
            raise HttpError(403, "blocked: only public web addresses can be opened in the reader")
    guard = sentinel.url_check(url)
    if guard["verdict"] == "dangerous" and not r.q.get("override"):
        return {"blocked": True, "guard": guard, "url": url}
    opener = urllib.request.build_opener(NoRedirect)
    cur = url
    for _ in range(5):
        u = urlparse(cur)
        try:
            pub = u.scheme in ("http", "https") and bool(u.hostname) and _public(u.hostname)
        except socket.gaierror:
            raise HttpError(502, "could not resolve host")
        if not pub:
            raise HttpError(403, "blocked: only public web addresses can be opened in the reader")
        try:
            resp = opener.open(urllib.request.Request(cur, headers={"User-Agent": "TRINITY-Web/1.0 (reader)", "Accept": "text/html,*/*;q=0.5"}), timeout=15)
            break
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                cur = urljoin(cur, e.headers["Location"])
                continue
            raise HttpError(502, f"site returned {e.code}")
        except Exception as e:
            raise HttpError(502, f"could not connect: {e}")
    else:
        raise HttpError(502, "too many redirects")
    raw = resp.read(3_000_000)
    ct = resp.headers.get("Content-Type", "")
    if "html" not in ct and "text" not in ct:
        return {"url": cur, "download": True, "type": ct, "size": len(raw), "guard": guard}
    txt = raw.decode(resp.headers.get_content_charset() or "utf-8", "replace")
    s = Sani(cur)
    s.feed(txt)
    COLLS["history"].add({"url": cur, "title": s.title.strip()[:120] or cur})
    return {"url": cur, "title": s.title.strip() or cur, "html": "".join(s.out), "guard": guard}


@route("POST", "/api/web/open-native")
def web_native(r):
    from . import sentinel
    g = sentinel.url_check(r.body["url"])
    if g["verdict"] == "dangerous" and not r.body.get("override"):
        return {"blocked": True, "guard": g}
    prof = util.DATA / "browser-profile"
    for b in ("chromium", "chromium-browser", "google-chrome", "firefox", "brave-browser"):
        exe = shutil.which(b)
        if exe:
            args = [exe, "--user-data-dir=" + str(prof), "--no-first-run", r.body["url"]] if "firefox" not in b else [exe, "--profile", str(prof), r.body["url"]]
            prof.mkdir(exist_ok=True)
            subprocess.Popen(args, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"ok": True, "engine": b}
    raise HttpError(501, "No full browser engine installed. Run: trinity install-engine")


wv = Store("web_vault", {"salt": None, "check": None, "items": []})
_vault_keys = {}


def _wf(pw, salt):
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 300_000)))


@route("POST", "/api/web/vault/unlock")
def wv_unlock(r):
    d = wv.load()
    if not d["salt"]:
        salt = secrets.token_bytes(16)
        f = _wf(r.body["password"], salt)
        wv.update(lambda x: x.update(salt=base64.b64encode(salt).decode(), check=f.encrypt(b"ok").decode()))
    else:
        f = _wf(r.body["password"], base64.b64decode(d["salt"]))
        try:
            f.decrypt(d["check"].encode())
        except Exception:
            raise HttpError(403, "wrong master password")
    tok = secrets.token_hex(8)
    _vault_keys[tok] = (f, now() + 900)
    return {"session": tok, "created": not d["salt"]}


def _vk(tok):
    k = _vault_keys.get(tok)
    if not k or k[1] < now():
        raise HttpError(401, "vault locked")
    _vault_keys[tok] = (k[0], now() + 900)
    return k[0]


def _rotate_vault(old, new, keep_recovery=False):
    """Re-encrypt every item under a new salt/key in ONE atomic store update (all-or-nothing)."""
    if len(new) < 10:
        raise HttpError(400, "new master password needs at least 10 characters")
    if new == old:
        raise HttpError(400, "new master password must differ from the old one")
    d = wv.load()
    if not d["salt"]:
        raise HttpError(409, "the vault has not been created yet")
    fo = _wf(old, base64.b64decode(d["salt"]))
    try:
        fo.decrypt(d["check"].encode())
    except Exception:
        audit("webvault.rotate_failed", "wrong master password", "web")
        raise HttpError(403, "wrong master password")
    salt = secrets.token_bytes(16)
    fn = _wf(new, salt)
    items = [{**i, "pw": fn.encrypt(fo.decrypt(i["pw"].encode())).decode()} for i in d["items"]]   # raises before any write
    nd = {**d, "salt": base64.b64encode(salt).decode(), "check": fn.encrypt(b"ok").decode(), "items": items}
    nd.pop("recovery", None)                      # a recovery blob wraps the OLD password: it is now useless
    wv.save(nd)
    _vault_keys.clear()
    tok = secrets.token_hex(8)
    _vault_keys[tok] = (fn, now() + 900)
    return len(items), tok


@route("POST", "/api/web/vault/rotate")
def wv_rotate(r):
    """Master-password change / key rotation; invalidates every unlocked session and any old recovery key."""
    n, tok = _rotate_vault(str(r.body.get("old", "")), str(r.body.get("new", "")))
    audit("webvault.rotate", {"items": n}, "web")
    return {"ok": True, "items": n, "session": tok, "recovery_key_invalidated": True}


def _recovery_fernet(key, salt):
    from cryptography.fernet import Fernet
    k = str(key).replace("-", "").replace(" ", "").upper()
    return Fernet(base64.urlsafe_b64encode(hashlib.pbkdf2_hmac("sha256", k.encode(), salt, 300_000)))


@route("POST", "/api/web/vault/recovery/create")
def wv_rec_create(r):
    """Issue a recovery key (shown ONCE). Only a blob that needs the key is stored. Re-issuing replaces the old key."""
    pw = str(r.body.get("password", ""))
    d = wv.load()
    if not d["salt"]:
        raise HttpError(409, "the vault has not been created yet")
    try:
        _wf(pw, base64.b64decode(d["salt"])).decrypt(d["check"].encode())
    except Exception:
        raise HttpError(403, "wrong master password")
    raw = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")            # 160 bits
    key = "-".join(raw[i:i + 4] for i in range(0, len(raw), 4))
    salt = secrets.token_bytes(16)
    blob = _recovery_fernet(key, salt).encrypt(pw.encode()).decode()
    wv.update(lambda x: x.__setitem__("recovery", {"salt": base64.b64encode(salt).decode(), "blob": blob, "t": now()}))
    audit("webvault.recovery_created", "", "web")
    return {"recovery_key": key, "warning": "Store this key offline. It is shown once and anyone holding it can open the vault."}


@route("POST", "/api/web/vault/recovery/use")
def wv_rec_use(r):
    """Forgot the master password: recovery key + a NEW master password. The old password is never revealed."""
    rec = wv.load().get("recovery")
    if not rec:
        raise HttpError(409, "no recovery key has been created for this vault")
    try:
        old = _recovery_fernet(r.body.get("recovery_key", ""), base64.b64decode(rec["salt"])).decrypt(rec["blob"].encode()).decode()
    except Exception:
        audit("webvault.recovery_failed", "", "web")
        raise HttpError(403, "wrong recovery key")
    n, tok = _rotate_vault(old, str(r.body.get("new", "")))
    audit("webvault.recovered", {"items": n}, "web")
    return {"ok": True, "items": n, "session": tok, "recovery_key_invalidated": True}


@route("POST", "/api/web/vault/list")
def wv_list(r):
    f = _vk(r.body["session"])
    return [{"id": i["id"], "site": i["site"], "user": i["user"], "t": i["t"]} for i in wv.load()["items"]]


@route("POST", "/api/web/vault/add")
def wv_add(r):
    f = _vk(r.body["session"])
    it = {"id": secrets.token_hex(4), "site": r.body["site"], "user": r.body["user"], "pw": f.encrypt(r.body["password"].encode()).decode(), "t": now()}
    wv.update(lambda d: d["items"].append(it))
    return {"ok": True}


@route("POST", "/api/web/vault/get")
def wv_get(r):
    f = _vk(r.body["session"])
    it = next((i for i in wv.load()["items"] if i["id"] == r.body["id"]), None)
    if not it:
        raise HttpError(404, "not found")
    audit("webvault.reveal", it["site"], "web")
    return {"password": f.decrypt(it["pw"].encode()).decode()}


@route("POST", "/api/web/vault/delete")
def wv_del(r):
    _vk(r.body["session"])
    wv.update(lambda d: d.__setitem__("items", [i for i in d["items"] if i["id"] != r.body["id"]]))
    return {"ok": True}


@route("GET", "/api/web/genpass")
def genpass(r):
    n = max(8, min(64, int(r.q.get("n", 20))))
    al = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789!@#$%^&*-_"
    while True:
        p = "".join(secrets.choice(al) for _ in range(n))
        if re.search(r"[a-z]", p) and re.search(r"[A-Z]", p) and re.search(r"\d", p) and re.search(r"[^\w]", p):
            return {"password": p}


@route("POST", "/api/web/breach-check")
def breach(r):
    """k-anonymity password check (only a 5-char hash prefix leaves the device)."""
    h = hashlib.sha1(r.body["password"].encode()).hexdigest().upper()
    try:
        with urllib.request.urlopen("https://api.pwnedpasswords.com/range/" + h[:5], timeout=8) as x:
            for l in x.read().decode().splitlines():
                suf, n = l.split(":")
                if suf == h[5:]:
                    return {"pwned": True, "count": int(n)}
        return {"pwned": False}
    except Exception:
        return {"pwned": None, "note": "offline - could not check"}
