# SPDX-License-Identifier: GPL-3.0-only
"""Regression checks for calendar, mail, reminders and assistant sharing."""
import os, sys, tempfile, time
d = tempfile.mkdtemp()
os.environ.update(HOME=d, TRINITY_HOME=d + "/h", TRINITY_DATA=d + "/d", TZ="Europe/London")
time.tzset()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
from types import SimpleNamespace as R
from trinity_core import app
app.load_services()
from trinity_core import pim, knowledge as k, util

bad = []
def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    ok or bad.append(name)

at = lambda *a: time.mktime(a + (0, 0, 0, -1))
days = lambda ev: [time.localtime(o["occ"])[1:5] for o in pim.occurrences(ev, ev["start"], ev["start"] + 100 * 86400)]
ev = {"start": at(2027, 1, 31, 9, 0), "repeat": "monthly"}
check("monthly 31st skips short months", [x[:2] for x in days(ev)] == [(1, 31), (3, 31)])
ev = {"start": at(2027, 3, 22, 9, 0), "repeat": "weekly", "count": 3}
check("weekly keeps time across DST, honours count", [x[2] for x in days(ev)] == [9, 9, 9])
check("multi-day event overlaps window", pim.occurrences({"start": 0, "end": 10 * 86400}, 3 * 86400, 4 * 86400))

ics = "BEGIN:VEVENT\r\nUID:u1\r\nDTSTART;TZID=America/New_York:20270110T090000\r\nSUMMARY:A\\, B\r\nRRULE:FREQ=WEEKLY;INTERVAL=2;COUNT=3;BYDAY=SU\r\nEND:VEVENT"
pim.cal_import(R(body={"ics": ics}))
e = pim.COLLS["events"].all()[0]
check("ICS zone, text, interval, count", time.localtime(e["start"]).tm_hour == 14 and e["title"] == "A, B" and len(days(e)) == 3)
out = pim.cal_export(R()).data.decode()
check("ICS export keeps rule", "INTERVAL=2;COUNT=3" in out and "A\\, B" in out)

class Fake:
    def __init__(s, raw): s.raw = raw
    def select(s, *a, **kw): pass
    def logout(s): pass
    def uid(s, cmd, *a):
        return ("OK", [b"1"]) if cmd == "SEARCH" else ("OK", [(b"1 (FLAGS ()", s.raw)])
real_acct = pim._acct
pim._acct = lambda *a: {"id": "x"}
for name, raw in (("bad date", b"Date: nonsense\r\nSubject: x\r\n\r\n"), ("bad subject charset", b"Subject: =?nope?q?x?=\r\n\r\n")):
    pim._imap = lambda a, raw=raw: Fake(raw)
    check("list survives " + name, len(pim.mail_list(R(q={}))) == 1)
pim._imap = lambda a: Fake(b"Content-Type: text/plain; charset=nope\r\n\r\nhi")
check("bad body charset opens", pim.mail_get(R(q={"uid": "1"}))["text"] == "hi")
check("embed keeps later text", "two" in pim.sanitize_html("<p>one</p><embed src=x><p>two</p>", ""))
pim._imap = lambda a: Fake(b'Content-Disposition: attachment; filename="../../n.txt"\r\n\r\nhello')
saved = pim.mail_attachment(R(body={"uid": "1", "index": 0}))
check("attachment saved inside Downloads", saved["path"].startswith("Downloads/") and not saved["quarantined"])

def step(t):
    s = k.make_plan(t)["steps"][0]
    return s["action"], s["args"]
a, g = step("remind me to call Sam tomorrow at 5pm")
check("reminder has due time", g["title"] == "call Sam" and time.localtime(g["due"]).tm_hour == 17)
for t in ("add task scan the receipts", "remind me to back up photos", "add task find passport"):
    check("stays a task: " + t, step(t)[0] == "task")
check("unclear time left in title", k.split_due("meet at 5") == ("meet at 5", None))

pim.COLLS["notes"].add({"title": "Bank", "body": "bank account number 12345678", "tags": []})
k.kg.update(lambda x: x.__setitem__("enabled", True))
k.touch()
seen = {}
def fake_llm(messages, system, cloud=None):
    seen.update(local=system, cloud=str(cloud))
    return "ok", "cloud"
k._llm = fake_llm
res = k.ai_chat(R(body={"message": "bank account", "history": [{"role": "assistant", "content": "secret-99", "private": True}]}))
check("unshared note and private history stay out of cloud prompt", "12345678" in seen["local"] and "12345678" not in seen["cloud"] and "secret-99" not in seen["cloud"] and not res["sources"])
import datetime as D
from trinity_core import rrule
first = lambda rule, n=4: [x.strftime("%m-%d") for x, _ in zip(rrule.walls(D.datetime(2027, 1, 12, 9), rule, 1, D.datetime(2030, 1, 1)), range(n))]
check("weekly on several days", first("FREQ=WEEKLY;BYDAY=TU,TH") == ["01-12", "01-14", "01-19", "01-21"])
check("second Tuesday", first("FREQ=MONTHLY;BYDAY=2TU", 3) == ["01-12", "02-09", "03-09"])
check("last weekday of month", first("FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1", 3) == ["01-29", "02-26", "03-31"])

series = ("BEGIN:VEVENT\nUID:s1\nDTSTART:20270111T090000\nSUMMARY:S\nRRULE:FREQ=WEEKLY;COUNT=3\nEND:VEVENT\n"
          "BEGIN:VEVENT\nUID:s1\nRECURRENCE-ID:20270118T090000\nDTSTART:20270119T100000\nSUMMARY:Moved\nEND:VEVENT")
pim.COLLS["events"].s.save({"items": []})
pim.cal_import(R(body={"ics": series}))
again = pim.cal_import(R(body={"ics": series}))
got = pim.cal_range(R(q={"from": at(2027, 1, 1, 0, 0), "to": at(2027, 3, 1, 0, 0)}))
check("moved date replaces original, re-import adds nothing", again["updated"] == 2 and [time.localtime(o["occ"]).tm_mday for o in got] == [11, 19, 25])

vcf = "BEGIN:VCARD\nVERSION:2.1\nFN;ENCODING=QUOTED-PRINTABLE:Jos=C3=A9\nEMAIL:j@x.org\nTEL:123\nEND:VCARD"
check("vCard import", pim.contacts_import(R(body={"data": vcf}))["imported"] == 1 and pim.COLLS["contacts"].all()[0]["name"] == "Jos\u00e9")
check("duplicate contact skipped", pim.contacts_import(R(body={"data": vcf}))["skipped"] == 1)
check("CSV import", pim.contacts_import(R(body={"data": "First Name,Last Name,E-mail Address\nAda,L,a@x.org\n"}))["imported"] == 1)

pim.mailcfg.save({"accounts": [{"id": "m", "email": "a@b.c", "user": "a", "password": "hunter2"}], "rules": [], "signature": ""})
check("password decrypts", real_acct("m")["password"] == "hunter2")
check("password not stored in clear", "hunter2" not in pim.mailcfg.path.read_text())
print(f"{len(bad)} failed")
sys.exit(1 if bad else 0)
