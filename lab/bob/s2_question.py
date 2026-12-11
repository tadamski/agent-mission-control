import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
set_control({})
n0 = len(read_events())
s = Session("s2_question", "/home/tomek/workspace/bob-notify-hub/lab/bob/ws")
assert s.expect(r"Build Anything", 40, clear=False)
s.drain(2); s.buf = b""
s.type("ask me a follow-up question about colour using the ask_followup_question tool before doing anything. Offer 3 suggested answers.")
s.drain(0.3); s.send("\r")
ev, i = wait_event(s, "PreToolUse", n0, 120, pred=lambda e: e["payload"].get("tool_name") == "ask_followup_question")
print("PreToolUse ask_followup_question:", bool(ev), time.strftime("%X"))
s.drain(10)   # observe if Notification fires for the question (docs: never)
print("--- screen at question:\n", s.screen_tail(2200))
s.snapshot("question_shown", 3500)
s.buf = b""
s.send("\x1b[B"); s.drain(0.5)  # down arrow -> select 2nd option (if list)
s.send("\r")
ev2, i2 = wait_event(s, "PostToolUse", n0, 30, pred=lambda e: e["payload"].get("tool_name") == "ask_followup_question")
print("PostToolUse ask:", bool(ev2))
# Bob will respond; wait for Stop or another prompt
ev3, i3 = wait_event(s, "Stop", n0, 90)
print("Stop:", bool(ev3))
s.drain(2); print("--- after:\n", s.screen_tail(1200))
s.type("/exit"); s.drain(0.5); s.send("\r")
ev4, _ = wait_event(s, "SessionEnd", n0, 15)
print("SessionEnd:", ev4 and ev4["payload"].get("reason"))
s.drain(3); print("alive:", s.alive()); s.close()
