#!/usr/bin/env python3
"""Lab logging hook for Bob. Appends one JSON line per event to events.jsonl.
Behaviour (decision/sleep/exit) is driven by control.json, re-read per event."""
import json, os, sys, time
LAB = os.path.dirname(os.path.abspath(__file__))
t0 = time.time(); m0 = time.monotonic()
raw = sys.stdin.read()
try:
    payload = json.loads(raw)
except Exception:
    payload = {"_unparsed": raw}
ev = payload.get("hook_event_name") if isinstance(payload, dict) else None

def rl(p):
    try: return os.readlink(p)
    except Exception as e: return "ERR:" + type(e).__name__
def rd(p, n=4000):
    try: return open(p, errors="replace").read(n)
    except Exception as e: return "ERR:" + type(e).__name__

def chain():
    out = []; pid = os.getpid()
    for _ in range(8):
        st = rd(f"/proc/{pid}/stat")
        try:
            rest = st[st.rindex(")") + 2:].split()
            ppid = int(rest[1]); pgrp = int(rest[2]); sess = int(rest[3]); tty = int(rest[4])
        except Exception:
            break
        cmd = rd(f"/proc/{pid}/cmdline", 300).replace("\0", " ").strip()
        out.append({"pid": pid, "comm": rd(f"/proc/{pid}/comm", 50).strip(), "cmd": cmd[:200],
                    "pgrp": pgrp, "sid": sess, "tty_nr": tty, "fd0": rl(f"/proc/{pid}/fd/0"),
                    "fd1": rl(f"/proc/{pid}/fd/1")})
        if ppid <= 1: break
        pid = ppid
    return out

ppid = os.getppid()
rec = {
    "ts": t0, "iso": time.strftime("%H:%M:%S", time.localtime(t0)) + f".{int(t0 % 1 * 1000):03d}",
    "event": ev, "payload": payload, "pid": os.getpid(), "ppid": ppid,
    "ppid_fd0": rl(f"/proc/{ppid}/fd/0"), "ppid_cgroup": rd(f"/proc/{ppid}/cgroup").strip(),
    "own_cgroup": rd("/proc/self/cgroup").strip(),
    "own_fd0": rl("/proc/self/fd/0"), "own_fd1": rl("/proc/self/fd/1"), "own_fd2": rl("/proc/self/fd/2"),
    "env_names": sorted(os.environ.keys()), "cwd_hook": os.getcwd(), "chain": chain(),
}
try:
    ctl = json.load(open(os.path.join(LAB, "control.json")))
except Exception:
    ctl = {}
c = ctl.get(ev) or {}
rec["control_applied"] = c
with open(os.path.join(LAB, "events.jsonl"), "a") as f:
    f.write(json.dumps(rec) + "\n")
if c.get("sleep"): time.sleep(c["sleep"])
out = ""
if ev == "PermissionRequest" and c.get("action") in ("allow", "deny"):
    d = {"behavior": c["action"]}
    if c["action"] == "deny": d["message"] = "lab deny"
    out = json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": d}})
    sys.stdout.write(out)
with open(os.path.join(LAB, "timing.jsonl"), "a") as f:
    f.write(json.dumps({"event": ev, "start": t0, "dur_ms": round((time.monotonic() - m0) * 1000, 1), "out": out, "exit": c.get("exit", 0)}) + "\n")
sys.exit(c.get("exit", 0))
