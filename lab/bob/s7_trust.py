import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
set_control({})
n0 = len(read_events())
s = Session("s7_trust", "/tmp/bob-lab-untrusted")
s.drain(12)
print("--- screen after 12s:\n", strip(s.all)[-2500:])
print("events so far:", [(e["event"], e["payload"].get("cwd")) for e in read_events()[n0:]])
s.snapshot("screen", 4000)
