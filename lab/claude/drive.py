#!/usr/bin/env python3
"""stdlib pty harness: drives one interactive claude session, logs raw output."""
import os, pty, select, time, re, json, sys, struct, fcntl, termios, signal
HERE = os.path.dirname(os.path.abspath(__file__))
EV = os.path.join(HERE, "events.jsonl")
RAW = open(os.path.join(HERE, "pty.raw"), "wb")
STEPLOG = open(os.path.join(HERE, "steps.log"), "w")
def log(*a):
    s = "%.1f %s" % (time.time()-T0, " ".join(str(x) for x in a)); STEPLOG.write(s+"\n"); STEPLOG.flush()
T0 = time.time()
pid, fd = pty.fork()
if pid == 0:
    os.chdir(os.path.join(HERE, "ws"))
    os.environ["TERM"] = "xterm-256color"
    os.execv(os.path.expanduser("~/.local/bin/claude"),
             ["claude", "--model", "haiku", "--permission-mode", "default"])
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 45, 150, 0, 0))
buf = b""
def pump(t):
    global buf
    end = time.time() + t
    while time.time() < end:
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
# 1: no decision -> prompt shown, wait 8s (Notification permission_prompt), approve
turn("Run this bash command and nothing else: echo lab-one", 1, hold=8)
# 2: hook allows live
open("/tmp/lab_claude_decision", "w").write("allow"); pump(1)
turn("Run this bash command and nothing else: echo lab-two", 2, hold=3)
# 3: allow still on, protected path write
turn("Use the Write tool to create the file .claude/lab-note.txt containing hi", 3, hold=8)
# 4: AskUserQuestion with allow decision (bare allow)
turn("Use the AskUserQuestion tool to ask me whether I prefer red or blue (two options). Then reply with my choice.", 4, hold=8)
os.remove("/tmp/lab_claude_decision")
# 5: subagent
turn("Use the Agent tool with the general-purpose subagent to reply with the single word ok, then say done.", 5, hold=5)
# 6: idle wait for idle_prompt
n=count("Notification"); pump(68); log("idle notif events:", count("Notification")-n); snap("idle")
send("/exit"); pump(0.5); send("\r"); wait_for(lambda: count("SessionEnd") >= 1, 15)
pump(2)
try: os.kill(pid, signal.SIGTERM)
except Exception: pass
log("done")
