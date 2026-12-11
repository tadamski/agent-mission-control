#!/usr/bin/env python3
"""E-RELOAD (Claude): does a running interactive session re-read permission settings?
Own pty child only; project-level .claude/settings.local.json in ws-reload/. Hard 200 s cap."""
import os, pty, select, time, re, json, sys, struct, fcntl, termios, signal
HERE = os.path.dirname(os.path.abspath(__file__))
WS = os.path.join(HERE, "ws-reload")
SET = os.path.join(WS, ".claude", "settings.local.json")
os.makedirs(os.path.dirname(SET), exist_ok=True)
HOOK = {"hooks": {e: [{"hooks": [{"type": "command", "command": "python3 " + os.path.join(WS, "evlog.py")}]}] for e in ("PreToolUse","PostToolUse","PermissionRequest")}}
def put(d): d = dict(d); d.update(HOOK); json.dump(d, open(SET, "w"))
EVL = os.path.join(WS, "ev.log")
open(EVL, "w").close()
def evlines(): return open(EVL).read().splitlines()
put({"permissions": {}})
for f in os.listdir(WS):
    if f[0] in "xe" and f.endswith(".t"): os.remove(os.path.join(WS, f))
T0 = time.time()
def log(*a): print("%5.1f" % (time.time()-T0), *a, flush=True)
pid, fd = pty.fork()
if pid == 0:
    os.chdir(WS); os.environ["TERM"] = "xterm-256color"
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
            except OSError: return
            buf += d
def text(): return re.sub(r"\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)", "", buf.decode("utf8", "replace"))
def send(s): os.write(fd, s.encode())
def prompting(): return "Doyouwant" in re.sub(r"\s+","",text()[-1500:])
def turn(label, prompt, expect_file=None, timeout=25):
    global buf
    buf = b""
    send(prompt); pump(0.4); send("\r")
    n0 = len(evlines()); end = time.time() + timeout; res = None
    while time.time() < end:
        pump(0.5)
        new = [l.split()[1] for l in evlines()[n0:]]
        if "PermissionRequest" in new: res = "PROMPTED"; break
        if "PostToolUse" in new: res = "RAN-SILENTLY"; break
        if prompting(): res = "PROMPTED(screen)"; break
    if res is None: res = "NO-RESULT:" + ",".join(new)
    exists = expect_file and os.path.exists(os.path.join(WS, expect_file))
    log("%-34s -> %-22s file_exists=%s" % (label, res, exists))
    if res.startswith("PROMPTED"):
        send("\x1b"); pump(2)   # Esc = reject
    pump(3)
    return res
try:
    pump(7)
    for _ in range(3):
        if "trust" in text().lower() and ("Enter" in text() or "Yes" in text()): send("\r"); pump(3)
        else: break
    pump(2)
    turn("R0 baseline touch x1 (no rule)", "Run exactly this Bash command, nothing else: touch x1.t", "x1.t")
    put({"permissions": {"allow": ["Bash(touch *)"]}}); log("-- wrote allow Bash(touch *); sleeping 3 s"); pump(3)
    turn("R1 touch x2 after live allow", "Run exactly this Bash command, nothing else: touch x2.t", "x2.t")
    put({"permissions": {"allow": ["Bash(touch *)"], "deny": ["Bash(touch *)"]}}); log("-- wrote deny too; sleeping 3 s"); pump(3)
    turn("R2 touch x3 after live deny", "Run exactly this Bash command, nothing else: touch x3.t", "x3.t", timeout=25)
    put({"permissions": {"defaultMode": "acceptEdits"}}); log("-- wrote defaultMode=acceptEdits; sleeping 3 s"); pump(3)
    turn("R3a Write e1.t before? (acceptEdits live)", "Use the Write tool to create the file e1.t containing the word hi. Nothing else.", "e1.t")
finally:
    os.kill(pid, signal.SIGTERM); pump(1)
    try: os.kill(pid, signal.SIGKILL)
    except ProcessLookupError: pass
    put({"permissions": {}}); log("done")
