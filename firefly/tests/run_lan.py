"""The handheld's own network, read-only, followed live.   python3 tests/run_lan.py"""
import json, os, socket, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from firefly import lan
from firefly.paths import Paths
from firefly.settings import Settings
from firefly.core import Core
from firefly.rnsconfig import build_config

ok = True
def check(cond, what):
    global ok
    print(("  PASS " if cond else "  FAIL ") + what, flush=True)
    ok = ok and bool(cond)
def wait(fn, secs):
    t = time.time()
    while time.time() - t < secs:
        if fn(): return True
        time.sleep(0.1)
    return False

print("reading the network")
snap = lan.snapshot()
check(isinstance(snap["ifaces"], list) and all("name" in i for i in snap["ifaces"]), f"snapshot: {[i['name'] for i in snap['ifaces']]}")
check(not any(i["name"] == "lo" for i in snap["ifaces"]), "loopback is never a network")
print(f"     internet via: {lan.default_route()}")
check(lan.ssid("no-such-if0") is None, "no Wi-Fi name for an interface that isn't Wi-Fi")

print("Stumps answering STUMP?")
good = {"stump": 1, "name": "macOS", "lxmf": "b9b7de41a6b23b7a6108eb76cce3e8dd", "release": "1.0.0-beta.50",
        "http": ["http://192.168.0.176/"], "here": "http://192.168.0.176/"}
check(lan._clean_stump(good)["here"] == "http://192.168.0.176/", "a Stump's card is read")
check(lan._clean_stump({**good, "lxmf": "zz"}) is None, "a card with a bad LXMF address is refused")
check(lan._clean_stump({**good, "http": ["javascript:x"], "here": "file:/x"})["here"] == "", "odd web addresses dropped")
check(lan._clean_stump({"name": "x"}) is None, "not a Stump: ignored")
srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); srv.bind(("127.0.0.1", 0)); port = srv.getsockname()[1]
def answer():
    data, addr = srv.recvfrom(64)
    if data.startswith(b"STUMP?"):
        srv.sendto(json.dumps(good).encode(), addr)
threading.Thread(target=answer, daemon=True).start()
found = lan.find_stumps(["127.0.0.1"], wait=1.0, port=port)
check(list(found) == [good["lxmf"]] and found[good["lxmf"]]["name"] == "macOS", "STUMP? asked and answered over UDP")

print("following the network live (a fake network, the real manager)")
tmp = tempfile.mkdtemp(); paths = Paths(tmp); paths.ensure()
s = Settings(paths.settings); s["share_instance"] = False; s["log_level"] = 2; s.save()
check("AutoInterface" not in build_config(s.data), "local discovery is no longer in the start-up config")
_start = lan.LanManager.start
lan.LanManager.start = lambda self: None          # the real one stays idle: we drive our own
core = Core(paths, log=lambda *a: None); core.start()
lan.LanManager.start = _start
net = {"ifaces": [], "internet": None}
attached, onlines = [], []
m = lan.LanManager(core, lister=lambda: json.loads(json.dumps(net)), stump_finder=lambda t: {good["lxmf"]: lan._clean_stump(good)})
m._attach = lambda names: (attached.append(set(names)), setattr(m, "auto", object()), setattr(m, "adopted", names))
real_detach = m._detach
m._detach = lambda: (setattr(m, "auto", None), setattr(m, "adopted", frozenset()))
core.on_interface_online = lambda: onlines.append(time.time())
core.lan = m
m._tick()
check(m.auto is None and m.summary()[0].startswith("No network"), "no network: says to join one in the OS settings")
net = {"ifaces": [{"name": "wlan0", "ipv4": "192.168.0.167", "broadcast": "192.168.0.255", "link_local": True,
                   "wifi": True, "up": True, "ssid": "Maison"}], "internet": "wlan0"}
m._tick()
check(attached == [{"wlan0"}], "Wi-Fi joined in ES after start: local discovery attached live")
check(len(onlines) == 1, "...and FireFly announces itself on it")
check(good["lxmf"] in m.stumps, "...and lists the Stump that answered STUMP?")
summ = m.summary()
check(summ[0].startswith("Wi-Fi Maison (wlan0) 192.168.0.167") and "Internet: yes" in summ[1], f"shown: {summ[:2]}")
m._tick()
check(attached == [{"wlan0"}] and len(onlines) == 1, "nothing changed: nothing redone")
net["ifaces"][0]["ssid"] = "Stump-LaBuche"; net["ifaces"][0]["ipv4"] = "192.168.4.23"; net["internet"] = None
m._tick()
check(len(onlines) == 2 and "Internet: no" in " ".join(m.summary()), "another network chosen in ES: followed, no internet shown")
net["ifaces"].append({"name": "usb0", "ipv4": "10.77.0.2", "broadcast": "10.77.0.255", "link_local": True,
                      "wifi": False, "up": True, "ssid": None})
m._tick()
check(attached[-1] == {"wlan0", "usb0"}, "a USB network adapter plugged in: discovery covers it too")
check(any("USB network (usb0) 10.77.0.2" in l for l in m.summary()), "shown as a USB network adapter")
core.settings["auto_interface"] = False
m._tick()
check(m.auto is None, "local discovery switched off in SETUP: detached live, no restart")
core.settings["auto_interface"] = True; core.settings["managed_config"] = False
m._tick()
check(m.auto is None, "with the user's own ~/.reticulum, FireFly adds nothing")
core.settings["managed_config"] = True
net = {"ifaces": [], "internet": None}
m._tick()
check(m.auto is None and not m.stumps, "network gone: discovery detached, Stump list cleared")

print("a real AutoInterface attached and detached at runtime")
m2 = lan.LanManager(core, lister=lambda: {"ifaces": [], "internet": None}, stump_finder=lambda t: {})
m2._attach(frozenset({"eth0"}))
check(m2.auto is not None and m2.auto in __import__("RNS").Transport.interfaces, "registered with Reticulum")
m2._detach()
check(m2.auto is None and all(getattr(i, "name", "") != lan.AUTO_NAME or i.detached for i in __import__("RNS").Transport.interfaces),
      "removed again cleanly")

print("a Local network link that fails while starting leaves no stray row")
from RNS.Interfaces.AutoInterface import AutoInterface as _Auto
_real = _Auto.final_init
def _fails(self): raise OSError(99, "Cannot assign requested address")
_Auto.final_init = _fails
m3 = lan.LanManager(core, lister=lambda: {"ifaces": [], "internet": None}, stump_finder=lambda t: {})
for _ in range(2):
    m3._attach(frozenset({"eth0"}))
_Auto.final_init = _real
strays = [str(i) for i in __import__("RNS").Transport.interfaces if getattr(i, "name", "") == lan.AUTO_NAME]
check(m3.auto is None and not strays, "nothing is left in Reticulum's interface list")

print("a Stump's door (Stump 1.0.0-beta.90): FireFly opens a link to it by itself")
import socket as _socket, threading as _threading
import RNS as _RNS
check(lan._clean_stump({"stump": 1, "lxmf": "ab" * 16, "http": ["http://10.0.0.5/"], "door": 4243})["door"] == 4243
      and lan._clean_stump({"stump": 1, "lxmf": "ab" * 16, "door": "4243"})["door"] == 0
      and lan._clean_stump({"stump": 1, "lxmf": "ab" * 16, "door": 80})["door"] == 0
      and lan._clean_stump({"stump": 1, "lxmf": "ab" * 16})["door"] == 0,
      "a STUMP? answer's door is a port number, or there is none")
check(lan._host_of("http://192.168.0.173/") == "192.168.0.173" and lan._host_of("http://192.168.0.173:8080/x") == "192.168.0.173"
      and lan._host_of("http://stump.local/") is None and lan._host_of("") is None, "the Stump's address is read from its 'here'")

_check = check
def check(cond, what, detail=None):
    _check(cond, what + ("" if cond or detail is None else f"  ({detail})"))
_wait = wait
def wait(fn, secs, what=None):
    r = _wait(fn, secs)
    if what is not None:
        check(r, what)
    return r

DOOR_PORT = 14243
class FakeDoor:
    """Stands in for a Stump's door: counts hellos, answers them while `answers` is set."""
    def __init__(self):
        self.sock = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.2", DOOR_PORT)); self.sock.settimeout(0.2)
        self.hellos, self.packets, self.answers, self.on = 0, [], True, True
        _threading.Thread(target=self.run, daemon=True).start()
    def run(self):
        while self.on:
            try:
                data, addr = self.sock.recvfrom(2048)
            except OSError:
                continue
            if data.startswith(lan.DOOR_HELLO):
                self.hellos += 1
                if self.answers:
                    self.sock.sendto(lan.DOOR_HELLO + b"ACK", addr)
            else:
                self.packets.append(data)
fake = FakeDoor()
STUMP = {"cd" * 16: {"name": "LaBuche", "lxmf": "cd" * 16, "release": "1.0.0-beta.90", "http": ["http://127.0.0.2/"],
                     "here": "http://127.0.0.2/", "door": DOOR_PORT, "seen": time.time()}}
lan.DOOR_HELLO_S, lan.DOOR_GONE_S, lan.DOOR_LISTEN_IP = 0.4, 2.0, "127.0.0.1"
m4 = lan.LanManager(core, lister=lambda: {"ifaces": [], "internet": None}, stump_finder=lambda t: {})
def doors(): return [str(i) for i in _RNS.Transport.interfaces if str(i).startswith("UDPInterface[")]

m4.stumps = dict(STUMP)
m4._tick_door(False)
check(m4.door is not None and doors() == [f"UDPInterface[Stump/127.0.0.1:{DOOR_PORT}]"], "a link is opened to the door, named for rnstatus", doors())
from firefly import ifaces as _ifaces
check(_ifaces.label(doors()[0]) == "Stump, over Wi-Fi", "NETWORK calls it 'Stump, over Wi-Fi'")
wait(lambda: fake.hellos >= 1, 3, "it says hello at once")
for _ in range(6):
    time.sleep(0.25); m4._tick_door(False)
check(fake.hellos >= 3, "and again, on and on, so the Stump keeps it at its door", fake.hellos)
check(m4.door_ack > 0, "the Stump's answers are noted")
m4.door.process_outgoing(b"\x00" * 40)
wait(lambda: len(fake.packets) >= 1, 3, "what Reticulum sends on it reaches the door")

held = m4.door
m4._tick_door(False)
check(m4.door is held, "the same Stump, still there: the link stays as it is")
fake.answers = False
t0 = time.time()
while time.time() - t0 < 4 and m4.door is not None:
    time.sleep(0.25); m4._tick_door(False)
check(m4.door is None and not doors(), "the Stump stops answering: the link is closed, no stray row", doors())
check("cd" * 16 not in m4.stumps, "and it is asked for again at the next look")

fake.answers = True
m4.stumps = dict(STUMP)
m4._tick_door(False)
check(m4.door is not None and len(doors()) == 1, "it answers again: the link is back, one row", doors())
m4._tick_door(True)
check(m4.door is not None and m4.door is not held and len(doors()) == 1, "the network changed: the link is made again, still one row", doors())
m4.stumps = {}
m4._tick_door(False)
check(m4.door is None and not doors(), "no Stump with a door any more: closed")

# The port taken by something else: the link can't open, and nothing is left behind.
# (Something that doesn't share it. FireFly's own earlier link, held a while by a forked stamp
# worker, does share: that is why the link above could open again at once. Another port here,
# so such a copy of the links above isn't in the way of this test.)
OTHER = DOOR_PORT + 1
blocker = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM); blocker.bind(("127.0.0.1", OTHER))
m4.stumps = {k: dict(v, door=OTHER) for k, v in STUMP.items()}
m4._tick_door(False)
check(m4.door is None and not doors(), "the port is taken: no link, no stray row", doors())
blocker.close()
m4._tick_door(False)
check(m4.door is None, "...and it isn't tried again at every look")
m4.door_retry_at = 0
m4._tick_door(False)
check(m4.door is not None and doors() == [f"UDPInterface[Stump/127.0.0.1:{OTHER}]"], "...but later, and then it opens", doors())
m4.stumps = {}; m4._tick_door(False)

_shared = type(core).shared_instance
type(core).shared_instance = property(lambda self: True)
m4.stumps = dict(STUMP); m4.door_retry_at = 0
m4._tick_door(False)
check(m4.door is None, "rnsd runs Reticulum: FireFly opens no link of its own")
type(core).shared_instance = _shared
fake.on = False
core.stop()
print("ALL PASSED" if ok else "SOME FAILED")
sys.stdout.flush(); os._exit(0 if ok else 1)
