import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
W = "/home/tomek/workspace/bob-notify-hub/lab/bob/ws"
for f in ("lab_a.txt","lab_b.txt","lab_c.txt","lab-note.txt"):
    for p in (os.path.join(W,f), os.path.join(W,".bob",f)):
        if os.path.exists(p): os.remove(p)
if os.path.exists("/tmp/bob-lab-outside.txt"): os.remove("/tmp/bob-lab-outside.txt")
ALLOW = {"PermissionRequest": {"action": "allow", "sleep": 0.2}}
DENY = {"PermissionRequest": {"action": "deny"}}
set_control(ALLOW)
n0 = len(read_events())
s = Session("s3_allow", W)
assert s.expect(r"Build Anything", 40, clear=False)
s.drain(2)
state = {"pr": 0}
def on_events(new):
    for e in new:
        if e["event"] == "PermissionRequest":
            state["pr"] += 1
            print(f"  PermissionRequest #{state['pr']} {e['payload']['tool_input']}")
            if state["pr"] == 1:
                set_control(DENY); print("  -> control now DENY")
            elif state["pr"] == 2:
                set_control(ALLOW); print("  -> control now ALLOW")
def on_prompt(txt):
    print("  *** approval prompt on screen:\n" + txt[-900:])
    s.snapshot(f"prompt_{state['pr']}", 2500)
    # Reject = down, down, enter
    s.send("\x1b[B"); s.drain(0.3); s.send("\x1b[B"); s.drain(0.3); s.send("\r")
ok = run_prompt(s, "Run these three shell commands, each as its own separate execute_command call, strictly one at a time and in this order: touch lab_a.txt ; touch lab_b.txt ; touch lab_c.txt . If one is rejected or denied, continue with the next anyway. Do nothing else.", on_events, on_prompt, 180)
print("prompt1 done:", ok)
print("files:", [f for f in ("lab_a.txt","lab_b.txt","lab_c.txt") if os.path.exists(os.path.join(W,f))])
n1 = len(read_events())
# forced prompt candidates
state["pr"] = 10
set_control(ALLOW)
ok = run_prompt(s, "Create /tmp/bob-lab-outside.txt containing the word x using write_file (outside the workspace). Then create .bob/lab-note.txt containing the word y using write_file. Do nothing else. If either is rejected, continue.", on_events, on_prompt, 180)
print("prompt2 done:", ok)
print("outside exists:", os.path.exists("/tmp/bob-lab-outside.txt"), "note exists:", os.path.exists(os.path.join(W,".bob","lab-note.txt")))
s.type("/exit"); s.drain(0.5); s.send("\r")
wait_event(s, "SessionEnd", n0, 15); s.drain(2); s.close()
set_control({})
