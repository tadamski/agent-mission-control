#!/usr/bin/env python3
"""stdlib pty harness: drives one interactive claude session, logs raw output."""
import os, pty, select, time, re, json, sys, struct, fcntl, termios, signal
HERE = os.path.dirname(os.path.abspath(__file__))
EV = os.path.join(HERE, "events.jsonl")
RAW = open(os.path.join(HERE, "pty.run2.raw"), "wb")
STEPLOG = open(os.path.join(HERE, "steps.run2.log"), "w")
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
turn2("A no decision, real prompt", "Run this bash command and nothing else: touch /tmp/lab-claude-a", hold=8)
setdec("allow")
turn2("B hook allow", "Run this bash command and nothing else: touch /tmp/lab-claude-b", hold=4)
turn2("C hook allow + deny rule", "Run this bash command and nothing else: touch /tmp/lab-claude-deny-1", hold=4, key="\x1b")
turn2("D hook allow + ask rule", "Run this bash command and nothing else: touch /tmp/lab-claude-ask-1", hold=6)
setdec("deny")
turn2("E hook deny", "Run this bash command and nothing else: touch /tmp/lab-claude-e", hold=4, key="\x1b")
setdec(None)
send("\x1b[Z"); pump(1.5); snap("after shift+tab")
turn2("F after shift+tab (mode)", "Use the Write tool to create the file f.txt containing hi", hold=4)
send("\x1b[Z"); pump(1); send("\x1b[Z"); pump(1); send("\x1b[Z"); pump(1); snap("cycled back?")
setdec("allow")
turn2("G mcp elicitation", "Call the mcp__lab__ask_name tool once and report the result.", hold=8, key="\x1b")
snap("final")
setdec(None)
send("/exit"); pump(0.5); send("\r"); wait_for(lambda: count("SessionEnd") >= 1, 15)
pump(2)
try: os.kill(pid, signal.SIGTERM)
except Exception: pass
log("done")
