#!/usr/bin/env python3
"""One long-lived `claude -p` stream-json process; edit project settings between turns; report permission_denials per turn."""
import os, sys, json, subprocess, time, select
WS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ws-r2")
CFG = os.path.join(WS, "cfg"); os.makedirs(CFG, exist_ok=True); SET = os.path.join(CFG, "settings.json")
def put(d): json.dump(d, open(SET, "w"))
put({"permissions": {}})
for f in os.listdir(WS):
    if f.endswith(".t"): os.remove(os.path.join(WS, f))
p = subprocess.Popen(["claude","-p","--model","haiku","--input-format","stream-json","--output-format","stream-json","--verbose","--permission-mode","default"],
    cwd=WS, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=dict(os.environ, CLAUDE_CONFIG_DIR=CFG), bufsize=1)
T0=time.time()
def turn(label, prompt, fname):
    p.stdin.write(json.dumps({"type":"user","message":{"role":"user","content":prompt}})+"\n"); p.stdin.flush()
    end=time.time()+60
    while time.time()<end:
        r,_,_=select.select([p.stdout],[],[],1)
        if not r: continue
        line=p.stdout.readline()
        if not line: print(label,"EOF"); return
        try: m=json.loads(line)
        except: continue
        if m.get("type")=="result":
            den=[ (d.get("tool_name"), (d.get("tool_input") or {}).get("command") or (d.get("tool_input") or {}).get("file_path")) for d in m.get("permission_denials",[])]
            print("%5.1f %-38s denied=%s file_created=%s" % (time.time()-T0,label,den,os.path.exists(os.path.join(WS,fname))), flush=True); return
    print(label,"TIMEOUT")
try:
    turn("U0 touch x1, user-level, no rule","Run exactly this Bash command, nothing else: touch x1.t","x1.t")
    put({"permissions":{"allow":["Bash(touch *)"]}}); time.sleep(0.3)
    turn("U1 touch x2 <=0.3s after USER-level allow","Run exactly this Bash command, nothing else: touch x2.t","x2.t")
    put({"permissions":{"allow":["Write"]}}); time.sleep(3)
    turn("U2 Write e1 after live allow Write","Use the Write tool to create e1.t containing hi. Nothing else.","e1.t")
    put({"permissions":{"allow":["Bash"]}}); time.sleep(3)
    turn("U3 touch x5 after live allow Bash (all)","Run exactly this Bash command, nothing else: touch x5.t","x5.t")
finally:
    p.kill()
