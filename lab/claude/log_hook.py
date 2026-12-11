#!/usr/bin/env python3
import sys, os, json, time
raw = sys.stdin.read()
try:
    data = json.loads(raw)
except Exception:
    data = {"_raw": raw[:500]}
ppid = os.getppid()
def rl(p):
    try: return os.readlink(p)
    except Exception as e: return "ERR:%s" % e
def rd(p):
    try: return open(p).read().strip()[:300]
    except Exception as e: return "ERR:%s" % e
env = {k: v for k, v in os.environ.items() if k.startswith("CLAUDE") or k in ("PTYXIS_VERSION","TERM","TERM_PROGRAM","DBUS_SESSION_BUS_ADDRESS_PRESENT")}
env = {k: (v if not any(s in k for s in ("KEY","TOKEN","SECRET")) else "<redacted>") for k, v in env.items()}
rec = {
  "t": time.time(), "event": data.get("hook_event_name"), "payload": data,
  "pid": os.getpid(), "ppid": ppid, "pgid": os.getpgid(0), "sid": os.getsid(0),
  "ppid_comm": rd("/proc/%d/comm" % ppid), "ppid_cmdline": rd("/proc/%d/cmdline" % ppid).replace("\0"," ")[:200],
  "ppid_fd0": rl("/proc/%d/fd/0" % ppid), "ppid_fd1": rl("/proc/%d/fd/1" % ppid), "ppid_fd2": rl("/proc/%d/fd/2" % ppid),
  "self_fd0": rl("/proc/self/fd/0"), "ppid_cgroup": rd("/proc/%d/cgroup" % ppid), "self_cgroup": rd("/proc/self/cgroup"),
  "ppid_stat_tty_nr": (rd("/proc/%d/stat" % ppid).rsplit(")",1)[-1].split()[4:5]),
  "self_tty_nr": (rd("/proc/self/stat").rsplit(")",1)[-1].split()[4:5]),
  "env": env,
  "env_keys_claude": sorted(k for k in os.environ if k.startswith("CLAUDE")),
}
# grandparent chain
chain=[]; p=ppid
for _ in range(4):
    st = rd("/proc/%d/stat" % p)
    if st.startswith("ERR"): break
    comm = st.split("(",1)[1].rsplit(")",1)[0]; pp=int(st.rsplit(")",1)[1].split()[1])
    chain.append((p, comm, rl("/proc/%d/fd/0" % p))); p=pp
rec["chain"]=chain
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "events.jsonl"), "a") as f:
    f.write(json.dumps(rec) + "\n")
# env-driven decision for experiments
mode = os.environ.get("LAB_DECISION") or ""
if not mode and os.path.exists("/tmp/lab_claude_decision"):
    mode = open("/tmp/lab_claude_decision").read().strip()
if data.get("hook_event_name") == "PermissionRequest" and mode in ("allow","deny"):
    d = {"behavior": mode}
    if mode=="deny": d["message"]="lab deny"
    print(json.dumps({"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":d}}))
