"""Private messages on a Stump, one thread per person: each person's lines only,
replies always to them, unread counted per person; "+ new DM" lists who is in our
room (the Stump's /names, asked once) and who else it has shown us; and "Write
directly" when this handheld has heard that person's FireFly.
   python3 tests/run_dm_threads.py"""
import os, sys, tempfile, time
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from firefly.paths import Paths
from firefly.settings import Settings
from firefly.core import Core
from firefly import stump
ok = True
def check(c, w):
    global ok; print(("  PASS " if c else "  FAIL ") + w); ok = ok and bool(c)

# -- without a screen ----------------------------------------------------------
msgs = [dict(id=1, outgoing=0, content="→ #main", title="", ts=1),
        dict(id=2, outgoing=0, content="[DM] <Zoe>: are you at the market?", title="", ts=2),
        dict(id=3, outgoing=1, content="/msg zoe yes, from 9", title="", ts=3),
        dict(id=4, outgoing=0, content="[DM] <max>: psst\n[DM] <Zoe>: see you there", title="", ts=4),
        dict(id=5, outgoing=0, content="<kiki> anyone?\n✓ ~bob", title="#lxmf", ts=5)]
filed = [(m["id"], k, p) for m, k, p in stump.file_messages(msgs) if p == "dm"]
check(filed == [(2, "zoe", "dm"), (3, "zoe", "dm"), (4, "max", "dm"), (4, "zoe", "dm")],
      f"each DM filed under its person, whatever the case; one batch, two people: {filed}")
th = stump.dm_threads(msgs)
check([(t["key"], t["name"]) for t in th] == [("zoe", "Zoe"), ("max", "max")],
      "threads newest first (a tie: the one written with first), named as they write their own name")
later = msgs + [dict(id=9, outgoing=0, content="[DM] <max>: later", title="", ts=9)]
check([t["key"] for t in stump.dm_threads(later)] == ["max", "zoe"], "a newer message puts its thread first")
seen = stump.people_seen(msgs)
check(seen["kiki"]["what"] == "wrote in #lora-mesh" and seen["bob"]["what"] == "joined #lora-mesh"
      and seen["zoe"]["what"] == "wrote to you", f"who the Stump has shown us, and where: {seen}")
check(stump.names_answer(msgs, "main") == (None, []), "no /names answer yet")
got = stump.names_answer(msgs + [dict(id=6, outgoing=0, content="#main: @zoe, kiki, ~Rod", title="", ts=6)], "main")
check(got == (6, ["zoe", "kiki", "Rod"]), f"/names read, its marks dropped: {got}")

# -- a Stump name to a FireFly address -------------------------------------------
rod = "c0ffee00112233445566778899aabbcc"
base, tagged = stump.stump_names_for("Rod", rod)
check(base == "Rod" and stump.matches_stump_name("rod", "Rod", rod) == "name", "the plain name: by display name only")
check(stump.matches_stump_name(tagged[0], "Rod", rod) == "tag", f"the tagged name ({tagged[0]}): that address")
check(stump.matches_stump_name(tagged[0], "Rod", "d" * 32) is None, "... and no other address with that name")
check(stump.matches_stump_name("rod@LaBuche3", "Rod", rod) == "name", "a name from another Stump of the chain")

# -- the screen ---------------------------------------------------------------
t = tempfile.mkdtemp(); p = Paths(t); p.ensure()
s = Settings(p.settings); s["radio"]["enabled"] = False; s["auto_interface"] = False; s["share_instance"] = False; s.save()
c = Core(p, log=lambda *a: None); c.start()
stp = "a8e7c0e088fc474c34360e91059be857"
zoe_ff = "0123456789abcdef0123456789abcdef"
kiki_ff = "fedcba9876543210fedcba9876543210"
c.store.upsert_peer(stp, "lxmf", name="LaBuche", hops=1, stump="LaBuche", stump_ver="1.0.0-beta.97")
c.store.upsert_peer(zoe_ff, "lxmf", name="Zoe", hops=2)
c.store.upsert_peer(kiki_ff, "lxmf", name="kiki", hops=2)
c.stumps[stp] = ("LaBuche", "1.0.0-beta.97")
now = time.time()
for m in msgs:
    c.store.add_message(stp, bool(m["outgoing"]), m["content"], "delivered" if m["outgoing"] else "received",
                        ts=now - 100 + m["id"], title=m["title"], unread=not m["outgoing"])
ns = stump.NodeState(); ns.room = "main"; ns.room_order = ["main", "lora-mesh"]
c.stump_state[stp] = ns
c.hops = lambda h: (c.store.peer(h) or {}).get("hops")
sent = []
c.send = lambda peer, text, method="auto", title="": sent.append((peer, text))

import pygame
from firefly.ui.app import App
from firefly.ui.screens import ChatScreen, DmPicker
from firefly.ui.widgets import Compose
app = App(c, size=(720, 720))
chat = ChatScreen(app, stp); app.push(chat); app.render()
ids = lambda: [m["id"] for m in chat._messages()]
check(chat.rooms() == ["main", "lora-mesh", stump.dm_view("Zoe"), stump.dm_view("max"), stump.NEW_DM],
      "rooms, then one pill per person, then + new DM")
chat.view = stump.dm_view("Zoe"); app.render()
check(ids() == [2, 3, 4], "Zoe's thread: what she wrote, what we wrote her")
lines = []
orig = ChatScreen._layout
def spy(self, m, f, maxw, is_stump, room_label=True, part=None):
    h, paint = orig(self, m, f, maxw, is_stump, room_label, part)
    lines.append(m["id"])
    return h, paint
check(chat.thread_name() == "Zoe", "the thread is with Zoe")
# the batch with max's and Zoe's lines: in Zoe's thread only Zoe's
from firefly.ui import draw as D
txt = []
od = D.text
D.text = lambda surf, font, text, *a, **k: (txt.append(text), od(surf, font, text, *a, **k))[1]
app.render()
D.text = od
check("see you there" in txt and "psst" not in txt, "a batch from two people: Zoe's line in her thread, not max's")
check(not any(x.startswith("[DM]") or x.startswith("/msg") for x in txt), "no [DM] <Zoe>: and no /msg on the lines")
chat.sel_id = 3; chat.handle("a")
check(isinstance(app.current, Compose) and "Zoe" in app.current.title, "A on our own line: still a reply to Zoe")
sent.clear(); app.current.on_done("ok!"); app.pop()
check(sent == [(stp, "/msg Zoe ok!")], "sent as /msg Zoe")

# unread, per person
chat.view = stump.dm_view("max"); app.render()
c.store.add_message(stp, False, "[DM] <Zoe>: one more thing", "received", ts=time.time() + 1, unread=True)
txt.clear(); D.text = lambda surf, font, text, *a, **k: (txt.append(text), od(surf, font, text, *a, **k))[1]
app.render(); D.text = od
check("DM·Zoe 1" in txt and "DM·max" in txt, f"Zoe's pill counts her new message, max's none: {[x for x in txt if x.startswith('DM·')]}")

# + new DM: who is here (asked once), who else was seen
chat.view = stump.NEW_DM; app.render()
check(("A", "choose someone") in chat.hints, "on + new DM: A chooses someone")
sent.clear(); chat.handle("a")
pick = app.current
check(isinstance(pick, DmPicker) and sent == [(stp, "/names")], "the picker opens and asks the Stump who is here, once")
rows = pick.rows()
check(("n", "asking the Stump who is here…", "") in rows, "until it answers: asking")
check([r[1] for r in rows if r[0] == "p"][:3] == ["Zoe", "kiki", "bob"] or {"kiki", "bob", "Zoe"} <= {r[1] for r in rows},
      "meanwhile, whoever it has shown us")
c.store.add_message(stp, False, "#main: @Zoe, kiki, ~Rod, R36-Operator", "received", ts=time.time() + 2)
web_me = type("W", (), {"nick": "R36-Operator", "state": "online", "online": True, "detail": "",
                        "stop": lambda self: None})()
c.web[stp] = web_me
rows = pick.rows()
here = [r[1] for r in rows[:rows.index(("h", "SEEN ON THIS STUMP", ""))] if r[0] == "p"] if ("h", "SEEN ON THIS STUMP", "") in rows else []
check(here == ["kiki", "Rod", "Zoe"], f"HERE IN #main: its answer, without us: {here}")
seen_rows = [r for r in rows if r[0] == "p" and r[1] not in here]
check([r[1] for r in seen_rows] == ["bob", "max"] and "wrote to you" in seen_rows[1][2],
      f"SEEN ON THIS STUMP: the others, newest first, with where: {seen_rows}")
app.render()
check(rows[-1] == ("t", "Type a name…", ""), "last: type a name")
pick.sel = [r[1] for r in rows if r[0] in ("p", "t")].index("Rod")
pick.handle("a")
check(app.current is chat and chat.shown_view() == stump.dm_view("Rod") and ids() == [],
      "picking Rod opens a new, empty thread with him")
check(stump.dm_view("Rod") in chat.rooms(), "... with its own pill")
chat.handle("start")
check(isinstance(app.current, Compose) and "Rod" in app.current.title, "START writes to Rod")
app.pop()
chat.view = stump.NEW_DM; chat.handle("a"); pick = app.current
pick.sel = len(pick._choosable(pick.rows())) - 1; pick.handle("a")
check(isinstance(app.current, Compose), "Type a name: a field")
app.current.buf = "~newbie"; app.current._finish()
check(app.current is chat and chat.thread_name() == "newbie", "... and its thread opens")

# write directly: Zoe's FireFly is heard, by name only; kiki's too
chat.view = stump.dm_view("Zoe"); chat.handle("y")
labels = [l for l, _ in app.current.items]
check(any(l.startswith("Write directly to Zoe") and l.endswith("?") for l in labels),
      f"Y in Zoe's thread: write directly, as a question (name only): {labels[:4]}")
item = next(a for l, a in app.current.items if l.startswith("Write directly to Zoe"))
app.pop(); item()
check(app.current is not chat and "anyone can announce it" in str(getattr(app.current, "__dict__", "")),
      "name only: asked first, with the address to check")
app.pop()
# a tagged Stump name points at one address: straight to the chat
tagged = stump.stump_names_for("Zoe", zoe_ff)[1][0]
c.store.add_message(stp, False, f"[DM] <{tagged}>: it's me, the other Zoe", "received", ts=time.time() + 3)
chat.view = stump.dm_view(tagged); chat.handle("y")
item = next((a for l, a in app.current.items if l == f"Write directly to {tagged}"), None)
check(item is not None, f"a tagged name: 'Write directly to {tagged}', no question mark")
app.pop(); item()
check(isinstance(app.current, ChatScreen) and app.current.peer == zoe_ff, "... opens the direct chat with that address")
app.pop()
check(c.fireflies_named("LaBuche") == [], "a Stump itself is never offered")
for size in ((640, 480), (720, 720)):
    a2 = App(c, size=size); ch = ChatScreen(a2, stp); a2.push(ch); ch.view = stump.dm_view("Zoe"); a2.render()
    ch.view = stump.NEW_DM; ch.handle("a"); a2.render()
check(True, "thread and picker draw at 640x480 and 720x720")
c.stop()
print("all passed" if ok else "FAILURES")
os._exit(0 if ok else 1)
