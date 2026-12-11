import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
W = "/home/tomek/workspace/bob-notify-hub/lab/bob/ws"
for f in ("hello2.txt","hello3.txt","lab_t1.txt","lab_t2.txt"):
    p=os.path.join(W,f)
    if os.path.exists(p): os.remove(p)
set_control({})
n0 = len(read_events())
s = Session("s5_timeout", W)
assert s.expect(r"Build Anything", 40, clear=False)
s.drain(2)
TIMEOUT = {"PermissionRequest": {"action": "allow", "sleep": 11}}
EXIT1 = {"PermissionRequest": {"action": "allow", "exit": 1}}
st = {"pr_ts": None, "wf_prompts": 0}
def on_events(new):
    for e in new:
        pl = e["payload"]; ti = pl.get("tool_input") or {}
        if e["event"] in ("PermissionRequest","PermissionResolved","Notification"):
            print(f"  EVENT {e['iso']} {e['event']} {ti.get('command') or ti.get('path')} {pl.get('decision') or pl.get('notification_type') or ''}")
        if e["event"] == "PermissionRequest": st["pr_ts"] = e["ts"]
        if e["event"] == "PostToolUse" and str(ti.get("path","")).endswith("hello3.txt"):
            set_control(TIMEOUT); print("  -> control TIMEOUT (sleep 11 > 10s default)")
        if e["event"] == "PermissionRequest" and ti.get("command") == "touch lab_t1.txt":
            set_control(EXIT1); print("  -> control EXIT1 (allow + exit 1)")
def on_prompt(txt):
    d = time.time() - st["pr_ts"] if st["pr_ts"] else -1
    print(f"  *** prompt visible {d:.2f}s after PermissionRequest hook started; kind={'write' if 'Write File' in txt else 'cmd'}")
    s.snapshot(f"prompt_{int(time.time())%1000}", 1500)
    if "Write File" in txt and st["wf_prompts"] == 0:
        st["wf_prompts"] += 1
        s.send("\x1b[B"); s.drain(0.3)   # "Approve edit tools for task"
    s.send("\r")
ok = run_prompt(s, "Do these four steps separately and strictly in order, each as its own tool call: 1) write_file hello2.txt containing a ; 2) write_file hello3.txt containing b ; 3) execute_command: touch lab_t1.txt ; 4) execute_command: touch lab_t2.txt . Do nothing else.", on_events, on_prompt, 200)
print("done:", ok)
print("events:", [e["event"] for e in read_events()[n0:]])
s.type("/exit"); s.drain(0.5); s.send("\r")
wait_event(s, "SessionEnd", n0, 15); s.drain(2); s.close(); set_control({})
