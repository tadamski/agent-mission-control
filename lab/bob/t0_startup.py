import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import Session
s = Session("t0_startup", "/home/tomek/workspace/bob-notify-hub/lab/bob/ws")
m = s.expect(r"(trust|Type your message|ask|>)", 40, clear=False)
s.drain(4)
print(s.snapshot("start", 3500))
print("ALIVE", s.alive())
s.type("/exit"); s.drain(0.3); s.send("\r")
s.drain(5)
print("ALIVE after /exit", s.alive())
s.snapshot("end", 1500)
s.close()
