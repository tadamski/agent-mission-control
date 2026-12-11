import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
W = os.path.join(LAB, "ws-r2")
base = json.load(open(os.path.join(LAB, "ws", ".bob", "settings.json")))
HOOKS = {"hooks": base["hooks"]}
SET = os.path.join(W, ".bob", "settings.json")
def put(extra=None):
    d = dict(HOOKS); d.update(extra or {}); json.dump(d, open(SET, "w"))
def appr(cmds, denied=()):
    return {"approval": {"allowedExecutors": [{"toolId": "execute_command", "approvedCommands": list(cmds), "deniedCommands": list(denied)}]}}
for f in os.listdir(W):
    if f.endswith(".t"): os.remove(os.path.join(W, f))
put(appr(["touch"])); set_control({})
s = Session("reload_r3", W)
assert s.expect(r"Build Anything", 40, clear=False), "no start"
s.drain(2)
def turn(label, fname):
    names = []
    def on_events(new): names.extend(e["event"] for e in new)
    def on_prompt(txt): s.send("\x1b[B"); s.drain(0.3); s.send("\x1b[B"); s.drain(0.3); s.send("\r")
    ok = run_prompt(s, f"Run exactly this one shell command with execute_command and nothing else: touch {fname}", on_events, on_prompt, 90)
    prompted = "PermissionRequest" in names
    print("%-46s prompted=%-5s created=%-5s stop=%s" % (label, prompted, os.path.exists(os.path.join(W, fname)), ok), flush=True)
try:
    turn("BC touch bc.t, project allow(touch) FROM START", "bc.t")
finally:
    s.close(); put()
