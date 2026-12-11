#!/usr/bin/env python3
"""One long-lived `claude -p` stream-json process; edit project settings between turns; report permission_denials per turn."""
import os, sys, json, subprocess, time, select
WS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ws-r2")
SET = os.path.join(WS, ".claude", "settings.local.json")
def put(d): json.dump(d, open(SET, "w"))
put({"permissions": {}})
for f in os.listdir(WS):
    if f.endswith(".t"): os.remove(os.path.join(WS, f))
p = subprocess.Popen(["claude","-p","--model","haiku","--input-format","stream-json","--output-format","stream-json","--verbose","--permission-mode","default"],
    cwd=WS, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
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
    turn("R0 touch x1, no rule","Run exactly this Bash command, nothing else: touch x1.t","x1.t")
    put({"permissions":{"allow":["Bash(touch *)"]}}); time.sleep(3)
    turn("R1 touch x2 after live allow(touch *)","Run exactly this Bash command, nothing else: touch x2.t","x2.t")
    put({"permissions":{"allow":["Bash(touch *)"],"deny":["Bash(touch *)"]}}); time.sleep(3)
    turn("R2 touch x3 after live deny","Run exactly this Bash command, nothing else: touch x3.t","x3.t")
    put({"permissions":{}}); time.sleep(3)
    turn("R2b touch x4 after rules removed","Run exactly this Bash command, nothing else: touch x4.t","x4.t")
    put({"permissions":{"defaultMode":"acceptEdits"}}); time.sleep(3)
    turn("R3 Write e1 after live acceptEdits","Use the Write tool to create e1.t containing hi. Nothing else.","e1.t")
finally:
    p.kill(); put({"permissions":{}})
