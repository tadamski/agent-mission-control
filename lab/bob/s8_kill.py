import sys, os, time, json, signal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
set_control({})
def tree(pid):
    out = os.popen(f"pstree -ap {pid} 2>/dev/null | head -5").read(); return out
for mode in ("SIGTERM", "SIGHUP_pty_close"):
    n0 = len(read_events())
    s = Session("s8_kill_" + mode, "/home/tomek/workspace/bob-notify-hub/lab/bob/ws")
    assert s.expect(r"Build Anything", 40, clear=False); s.drain(2)
    ev = read_events()[n0:]
    print(mode, "events before kill:", [e["event"] for e in ev])
    wpid = ev[0]["ppid"]
    print("  worker pid", wpid, "supervisor(sess leader) pid", s.pid)
    if mode == "SIGTERM":
        os.kill(s.pid, signal.SIGTERM)       # signal supervisor only
    else:
        os.close(s.fd)                        # close pty master == terminal closed
    time.sleep(4)
    try: os.waitpid(s.pid, os.WNOHANG)
    except Exception: pass
    print("  worker alive after 4s:", os.path.exists(f"/proc/{wpid}"), "supervisor alive:", os.path.exists(f"/proc/{s.pid}") and open(f"/proc/{s.pid}/stat").read().split()[2])
    print("  events after:", [e["event"] for e in read_events()[n0:]])
    if os.path.exists(f"/proc/{wpid}"): os.kill(wpid, signal.SIGKILL); print("  killed lingering worker")
