import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
W = os.path.join(LAB, "ws-r2"); HOME = os.path.join(LAB, "home-r2")
base = json.load(open(os.path.join(LAB, "ws", ".bob", "settings.json")))
json.dump({"hooks": base["hooks"]}, open(os.path.join(W, ".bob", "settings.json"), "w"))
set_control({})
CMDS = ["ls", "ls -la /tmp | head -3", "git status", "cd /home/tomek/workspace && ls", "git diff --stat",
        "grep -r foo . | head -2", "mvn -v", "echo \"$(date)\"", "ls; pwd", "sleep 1", "ps -eo pid,args | head -2",
        "export FOO=1 && echo $FOO", "head -n 1 /home/tomek/workspace/bob-notify-hub/DESIGN-v3.md", "cat /etc/hostname", "touch zz.t"]
s = Session("matrix_real", W)
assert s.expect(r"Build Anything", 60, clear=False), "no start: " + s.screen_tail(600)
s.drain(2)
evs = []
def on_events(new): evs.extend(new)
def on_prompt(txt): s.send("\x1b[B"); s.drain(0.3); s.send("\x1b[B"); s.drain(0.3); s.send("\r")
prompt = "Run each of these shell commands as its own separate execute_command call, strictly one at a time, in order. If one is rejected, continue with the next. Do nothing else. Commands:\n" + "\n".join("%d) %s" % (i+1, c) for i, c in enumerate(CMDS))
ok = run_prompt(s, prompt.replace("\n", " || "), on_events, on_prompt, 240)
print("finished:", ok)
pre = [e for e in evs if e["event"] == "PreToolUse" and e["payload"].get("tool_name") == "execute_command"]
perm = [e for e in evs if e["event"] == "PermissionRequest"]
pc = [e["payload"]["tool_input"].get("command") for e in perm]
for e in pre:
    c = e["payload"]["tool_input"].get("command")
    print("%-60s %s" % (c[:60], "PROMPTED" if c in pc else "silent"))
s.close()
