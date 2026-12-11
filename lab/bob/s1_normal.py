import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
set_control({})
n0 = len(read_events())
s = Session("s1_normal", "/home/tomek/workspace/bob-notify-hub/lab/bob/ws")
assert s.expect(r"Build Anything", 40, clear=False)
s.drain(2)
s.buf = b""
s.type("create a file hello.txt in this directory containing the single word hello")
s.drain(0.3); s.send("\r")
ev, i = wait_event(s, "PermissionRequest", n0, 120)
print("PermissionRequest seen:", bool(ev), time.strftime("%X"))
s.drain(2)
print("--- screen at prompt:\n", s.screen_tail(1800))
s.snapshot("prompt_shown", 3000)
s.drain(8)   # let the 6s Notification fire
ev2, i2 = wait_event(s, "Notification", n0, 1)
print("Notification within ~10s:", bool(ev2))
s.buf = b""
s.send("\r")   # default option = approve once?
ev3, i3 = wait_event(s, "PermissionResolved", n0, 20)
print("PermissionResolved:", bool(ev3))
ev4, i4 = wait_event(s, "Stop", n0, 120)
print("Stop:", bool(ev4), time.strftime("%X"))
s.drain(2); s.snapshot("after_stop", 3000)
print("--- screen after stop:\n", s.screen_tail(1500))
# idle wait 66s
ev5, _ = wait_event(s, "Notification", n0, 70, pred=lambda e: e["payload"].get("notification_type") == "idle_prompt")
print("idle_prompt:", bool(ev5), time.strftime("%X"))
# Ctrl+C twice
s.send("\x03"); s.drain(1.0); s.snapshot("after_ctrlc1", 1500); print("--- after ctrl-c 1:\n", s.screen_tail(800))
s.send("\x03")
ev6, _ = wait_event(s, "SessionEnd", n0, 15)
print("SessionEnd:", bool(ev6), time.strftime("%X"))
s.drain(3)
print("alive:", s.alive())
s.close()
