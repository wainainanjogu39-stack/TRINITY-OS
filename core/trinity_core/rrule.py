# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""The calendar repeat rules real exports use: DAILY to YEARLY with BYDAY, BYMONTHDAY, BYMONTH, BYSETPOS and WKST."""
import calendar, datetime as dt, re

DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
KEYS = {"FREQ", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}


def parse(text):
    """Return the rule as a dict; raise ValueError for anything this module cannot follow exactly."""
    r = dict(p.split("=", 1) for p in text.split(";") if p)
    if set(r) - KEYS or r.get("FREQ") not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
        raise ValueError("unsupported rule")
    for k in ("BYMONTHDAY", "BYMONTH", "BYSETPOS"):
        r[k] = [int(x) for x in r[k].split(",")] if k in r else []
    days = []
    for x in r.get("BYDAY", "").split(",") if r.get("BYDAY") else []:
        m = re.fullmatch(r"([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)", x)
        if not m:
            raise ValueError("bad BYDAY")
        days.append((int(m[1]) if m[1] else None, DAYS.index(m[2])))
    r["BYDAY"], r["WKST"] = days, DAYS.index(r.get("WKST", "MO"))
    return r


def walls(start, text, interval, last):
    """Yield wall-clock datetimes from start (naive) up to the date of `last`, in order."""
    r = parse(text)
    freq, byday, bymd, bym = r["FREQ"], r["BYDAY"], r["BYMONTHDAY"], r["BYMONTH"]
    if freq == "WEEKLY" and not byday:
        byday = [(None, start.weekday())]
    if freq == "MONTHLY" and not byday and not bymd:
        bymd = [start.day]
    if freq == "YEARLY" and not byday and not bymd:
        bymd, bym = [start.day], bym or [start.month]
    first = start.date()
    for i in range(20000):
        n = i * interval
        if freq == "DAILY":
            a, length = first + dt.timedelta(n), 1
        elif freq == "WEEKLY":
            a, length = first - dt.timedelta((first.weekday() - r["WKST"]) % 7) + dt.timedelta(7 * n), 7
        elif freq == "MONTHLY":
            y, m = divmod(first.year * 12 + first.month - 1 + n, 12)
            a, length = dt.date(y, m + 1, 1), calendar.monthrange(y, m + 1)[1]
        else:
            a = dt.date(first.year + n, 1, 1)
            length = 366 if calendar.isleap(a.year) else 365
        if a > last.date():
            return
        found = []
        for d in (a + dt.timedelta(j) for j in range(length)):
            mlen = calendar.monthrange(d.year, d.month)[1]
            if bym and d.month not in bym:
                continue
            if bymd and d.day not in bymd and d.day - mlen - 1 not in bymd:
                continue
            if byday:
                if freq == "YEARLY" and not bym:
                    pos, size = d.timetuple().tm_yday, length
                else:
                    pos, size = d.day, mlen
                nth, rnth = (pos - 1) // 7 + 1, -((size - pos) // 7 + 1)
                if not any(wd == d.weekday() and o in (None, nth, rnth) for o, wd in byday):
                    continue
            found.append(d)
        if r["BYSETPOS"]:
            found = sorted({found[p - 1 if p > 0 else p] for p in r["BYSETPOS"] if p and abs(p) <= len(found)})
        for d in found:
            if d >= first:
                yield dt.datetime.combine(d, start.time())
