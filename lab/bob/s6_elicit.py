import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
W = "/home/tomek/workspace/bob-notify-hub/lab/bob/ws"
set_control({})
n0 = len(read_events())
s = Session("s6_elicit", W)
assert s.expect(r"Build Anything", 40, clear=False)
s.drain(3); print("--- start screen tail:\n", s.screen_tail(500)); s.buf = b""
s.type("Use the lab_form tool from the labform MCP server (no arguments). Do nothing else.")
s.drain(0.3); s.send("\r")
t_end = time.time() + 60; seen = n0; stage = 0
while time.time() < t_end:
    s.pump(0.2)
    ev = read_events()
    for e in ev[seen:]:
        ti = e["payload"].get("tool_input") or {}
        print("  EVENT", e["iso"], e["event"], e["payload"].get("tool_name"), e["payload"].get("notification_type") or e["payload"].get("decision") or "")
    seen = len(ev)
    txt = strip(s.buf)
    if "Press Enter to confirm" in txt[-1500:] and stage == 0:
        stage = 1; print("--- approval prompt:\n", txt[-1200:]); s.snapshot("mcp_prompt", 2500)
        s.buf = b""; s.send("\r"); s.drain(1)
    if stage >= 1 and any(k in txt[-2500:] for k in ("Lab form", "Fruit", "fruit")) and stage < 2:
        stage = 2; form_t = time.time(); print("--- FORM visible:\n", txt[-1800:]); s.snapshot("mcp_form", 3000)
    if stage == 2 and time.time() - form_t > 9:
        stage = 3; print("answering form"); s.buf = b""; s.send("\r"); s.drain(1.5); s.send("\r")
    if any(e["event"] == "Stop" for e in ev[n0:]): break
s.drain(2); print("--- end:\n", s.screen_tail(900))
print("events:", [e["event"] for e in read_events()[n0:]])
s.type("/exit"); s.drain(0.5); s.send("\r")
wait_event(s, "SessionEnd", n0, 15); s.drain(2); s.close()
