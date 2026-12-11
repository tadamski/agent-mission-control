import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
W = "/home/tomek/workspace/bob-notify-hub/lab/bob/ws"
for f in ("lab_d.txt","lab_e.txt","lab_f.txt"):
    p=os.path.join(W,f)
    if os.path.exists(p): os.remove(p)
set_control({})
n0 = len(read_events())
s = Session("s4_ctrly", W)
assert s.expect(r"Build Anything", 40, clear=False)
s.drain(2); s.buf = b""
# --- /permissions UI
s.type("/permissions"); s.drain(0.6); print("--- typed /permissions:\n", s.screen_tail(900)); s.buf=b""
s.send("\r"); s.drain(1.5)
print("--- /permissions UI:\n", s.screen_tail(2500)); s.snapshot("permissions_ui", 3000)
s.send("\x1b"); s.drain(1.0); s.buf = b""
# --- Ctrl+Y on
s.send("\x19"); s.drain(1.2)
print("--- after Ctrl+Y #1:\n", s.screen_tail(1200)); s.snapshot("ctrly_on", 1500); s.buf = b""
def on_events(new):
    for e in new:
        if e["event"] in ("PermissionRequest","PermissionResolved","Notification"):
            print("  EVENT", e["event"], e["payload"].get("tool_input"), e["payload"].get("decision"))
def on_prompt(txt):
    print("  *** approval prompt on screen (Ctrl+Y on):\n" + txt[-700:]); s.snapshot("prompt_ctrly_on", 2500)
    s.send("\r")
ok = run_prompt(s, "Run the shell command: touch lab_d.txt . Do nothing else.", on_events, on_prompt, 120)
print("P1 (Ctrl+Y ON) done", ok, "lab_d exists:", os.path.exists(os.path.join(W,"lab_d.txt")))
ev_p1 = [e["event"] for e in read_events()[n0:]]
print("   events:", ev_p1)
# --- Ctrl+Y off
s.send("\x19"); s.drain(1.2); print("--- after Ctrl+Y #2:\n", s.screen_tail(900)); s.buf=b""
n1 = len(read_events())
def on_prompt2(txt):
    print("  *** approval prompt on screen (Ctrl+Y off):", "Approve Once" in txt); s.snapshot("prompt_ctrly_off", 2500)
    s.send("\r")
ok = run_prompt(s, "Run the shell command: touch lab_e.txt . Do nothing else.", on_events, on_prompt2, 120)
print("P2 (Ctrl+Y OFF) done", ok, "lab_e exists:", os.path.exists(os.path.join(W,"lab_e.txt")))
print("   events:", [e["event"] for e in read_events()[n1:]])
s.type("/exit"); s.drain(0.5); s.send("\r")
wait_event(s, "SessionEnd", n0, 15); s.drain(2); s.close()
