#!/usr/bin/env python3
"""stdlib pty harness: drives one interactive claude session, logs raw output."""
import os, pty, select, time, re, json, sys, struct, fcntl, termios, signal
HERE = os.path.dirname(os.path.abspath(__file__))
EV = os.path.join(HERE, "events.jsonl")
RAW = open(os.path.join(HERE, "pty.run4.raw"), "wb")
STEPLOG = open(os.path.join(HERE, "steps.run4.log"), "w")
def log(*a):
    s = "%.1f %s" % (time.time()-T0, " ".join(str(x) for x in a)); STEPLOG.write(s+"\n"); STEPLOG.flush()
T0 = time.time()
pid, fd = pty.fork()
if pid == 0:
    os.chdir(os.path.join(HERE, "ws"))
    os.environ["TERM"] = "xterm-256color"
    os.execv(os.path.expanduser("~/.local/bin/claude"),
             ["claude", "--model", "haiku", "--permission-mode", "default", "--mcp-config", os.path.join(HERE,"mcp.json"), "--strict-mcp-config"])
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 45, 150, 0, 0))
buf = b""
LAST=[None]
def sample():
    try:
        d=json.load(open(os.path.expanduser('~/.claude/sessions/%d.json'%pid)))
        cur=(d.get('status'),d.get('waitingFor'))
    except Exception as e: cur=('ERR',str(e)[:40])
    if cur!=LAST[0]:
        LAST[0]=cur; log('SESSIONFILE',cur)
def pump(t):
    global buf
    end = time.time() + t
    while time.time() < end:
        sample()
        r, _, _ = select.select([fd], [], [], 0.2)
        if r:
            try: d = os.read(fd, 65536)
            except OSError: return False
            if not d: return False
            RAW.write(d); RAW.flush(); buf += d
    return True
def evs():
    try: return [json.loads(l) for l in open(EV)]
    except FileNotFoundError: return []
def count(name): return sum(1 for e in evs() if e["event"] == name)
def text(): return re.sub(r"\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)", "", buf.decode("utf8", "replace"))
def wait_for(pred, timeout):
    end = time.time() + timeout
    while time.time() < end:
        pump(0.5)
        if pred(): return True
    return False
def send(s): os.write(fd, s.encode()); log("SEND", repr(s))
def snap(label):
    t = text()[-700:]; log("SCREEN[%s]:" % label, repr(re.sub(r"\s+", " ", t)[-400:]))

# startup
pump(6); snap("start")
for _ in range(3):
    if "trust" in text().lower() and "Enter" in text():
        send("\r"); pump(3); snap("after trust")
    else: break
wait_for(lambda: count("SessionStart") >= 1, 30); log("SessionStart", count("SessionStart")); pump(2)
def turn(prompt, stop_n, hold=0, approve=True, timeout=60):
    n_perm = count("PermissionRequest"); n_notif = count("Notification")
    send(prompt); pump(0.5); send("\r")
    ok = wait_for(lambda: count("Stop") >= stop_n or count("PermissionRequest") > n_perm or "Do you want" in text()[-1500:], 40)
    snap("after prompt"); log("perm events:", count("PermissionRequest")-n_perm)
    if count("Stop") < stop_n:
        pump(hold); snap("held %ss" % hold); log("notif events during hold:", count("Notification")-n_notif)
        if approve: send("\r")
        wait_for(lambda: count("Stop") >= stop_n, timeout)
    log("Stop count", count("Stop"))

def setdec(v):
    if v is None:
        try: os.remove("/tmp/lab_claude_decision")
        except FileNotFoundError: pass
    else: open("/tmp/lab_claude_decision","w").write(v)
    pump(0.5)
def turn2(label, prompt, hold=0, key="\r", timeout=40):
    stop0 = count("Stop"); log("=== ", label, "decision=", open("/tmp/lab_claude_decision").read() if os.path.exists("/tmp/lab_claude_decision") else None)
    ev0 = len(evs())
    send(prompt); pump(0.5); send("\r")
    wait_for(lambda: count("Stop") > stop0 or (hold and len(evs())>ev0 and any(e["event"] in ("PermissionRequest","Elicitation") for e in evs()[ev0:])), timeout)
    pump(1)
    if count("Stop") == stop0:
        snap("prompt shown"); pump(hold); snap("held")
        send(key)
        wait_for(lambda: count("Stop") > stop0, timeout)
    log("new events:", [e["event"]+":"+str(e["payload"].get("tool_name") or e["payload"].get("notification_type") or "") for e in evs()[ev0:]])
    snap("end")
    pump(1)
setdec(None)
pump(2)
turn2("H esc at permission prompt", "Run this bash command and nothing else: touch /tmp/lab-claude-n1", hold=3, key="\x1b")
pump(3)
turn2("Q AskUserQuestion then answer", "Use the AskUserQuestion tool to ask me red or blue. Then reply with my choice.", hold=3, key="\r")
pump(3)
send("/exit"); pump(0.5); send("\r"); wait_for(lambda: count("SessionEnd") >= 1, 15)
pump(2)
try: os.kill(pid, signal.SIGTERM)
except Exception: pass
log("done")
