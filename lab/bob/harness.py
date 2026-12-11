#!/usr/bin/env python3
"""Minimal pty/expect harness for Bob Shell (stdlib only)."""
import fcntl, json, os, re, select, signal, struct, sys, termios, time, pty

LAB = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(LAB, "runs")
BOB = os.path.expanduser("~/.npm-global/bin/bob")
ANSI = re.compile(rb"\x1b\[[0-9;?<>=! ]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]|\x1b[()][0-9A-B]|\x1b[=>78]")


def strip(b: bytes) -> str:
    t = ANSI.sub(b"", b).decode("utf8", "replace")
    return t.replace("\r", "")


class Session:
    def __init__(self, name, cwd, args=(), rows=45, cols=140, extra_env=None):
        os.makedirs(RUNS, exist_ok=True)
        self.name = name
        self.raw = open(os.path.join(RUNS, name + ".raw"), "wb")
        self.chunks = open(os.path.join(RUNS, name + ".chunks.jsonl"), "w")
        self.buf = b""      # unread-by-expect window
        self.all = b""
        self.t0 = time.time()
        env = dict(os.environ)
        for k in ("BOB_SESSION", "BOB_SUPERVISED"):
            env.pop(k, None)
        env["LAB_MARK"] = "1"
        env["TERM"] = "xterm-256color"
        env.update(extra_env or {})
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(cwd)
            os.execvpe(BOB, [BOB, *args], env)
        self.pid, self.fd = pid, fd
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        self.log(f"spawned pid={pid} cwd={cwd} args={list(args)}")

    def log(self, msg):
        self.chunks.write(json.dumps({"t": round(time.time() - self.t0, 3), "note": msg}) + "\n")
        self.chunks.flush()

    def pump(self, timeout=0.2):
        r, _, _ = select.select([self.fd], [], [], timeout)
        if not r:
            return b""
        try:
            d = os.read(self.fd, 65536)
        except OSError:
            return b""
        if d:
            self.raw.write(d); self.raw.flush()
            self.chunks.write(json.dumps({"t": round(time.time() - self.t0, 3), "out": d.decode("latin1")}) + "\n")
            self.chunks.flush()
            self.buf += d; self.all += d
            # answer common terminal queries so TUI does not stall
            if b"\x1b[6n" in d:
                os.write(self.fd, b"\x1b[10;10R")
            if b"\x1b[c" in d or b"\x1b[0c" in d:
                os.write(self.fd, b"\x1b[?62;c")
        return d

    def expect(self, pattern, timeout=30, clear=True):
        """Wait for regex (on ANSI-stripped text of unread output). Returns match or None."""
        end = time.time() + timeout
        rx = re.compile(pattern, re.S | re.I)
        while time.time() < end:
            self.pump(0.2)
            m = rx.search(strip(self.buf))
            if m:
                self.log(f"expect OK {pattern!r}")
                if clear:
                    self.buf = b""
                return m
            if not self.alive():
                self.pump(0.2)
                break
        self.log(f"expect TIMEOUT {pattern!r}")
        return None

    def drain(self, secs):
        end = time.time() + secs
        while time.time() < end:
            self.pump(0.1)

    def send(self, data):
        if isinstance(data, str):
            data = data.encode()
        self.log(f"send {data!r}")
        os.write(self.fd, data)

    def type(self, text, delay=0.02):
        for ch in text:
            self.send(ch); self.drain(delay)

    def snapshot(self, label, tail=6000):
        txt = strip(self.all)[-tail:]
        p = os.path.join(RUNS, f"{self.name}.{label}.txt")
        open(p, "w").write(txt)
        return txt

    def screen_tail(self, n=2500):
        return strip(self.buf)[-n:]

    def alive(self):
        try:
            pid, st = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            return False
        if pid:
            self.status = st
            return False
        return True

    def close(self):
        if self.alive():
            try:
                os.kill(self.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            for _ in range(30):
                self.drain(0.1)
                if not self.alive():
                    break
            else:
                try:
                    os.kill(self.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        self.raw.close(); self.chunks.close()


EVENTS = os.path.join(LAB, "events.jsonl")
CONTROL = os.path.join(LAB, "control.json")


def read_events():
    try:
        return [json.loads(l) for l in open(EVENTS)]
    except FileNotFoundError:
        return []


def set_control(d):
    json.dump(d, open(CONTROL, "w"))


def wait_event(s, name, since=0, timeout=60, pred=None):
    """Pump the pty until an event `name` (index >= since) is logged. Returns (event, new_index) or (None, since)."""
    end = time.time() + timeout
    while time.time() < end:
        s.pump(0.2)
        ev = read_events()
        for i in range(since, len(ev)):
            if ev[i]["event"] == name and (pred is None or pred(ev[i])):
                return ev[i], i + 1
        if not s.alive():
            s.pump(0.3)
            break
    return None, since


def run_prompt(s, text, on_events=None, on_prompt=None, timeout=150, label="p"):
    """Type prompt, loop until Stop. on_events(list_of_new_events) / on_prompt(screen_text) callbacks."""
    n_start = len(read_events())
    s.buf = b""
    s.type(text); s.drain(0.3); s.send("\r")
    seen = n_start; end = time.time() + timeout; handled_prompt_at = 0
    while time.time() < end:
        s.pump(0.2)
        ev = read_events()
        new = ev[seen:]
        seen = len(ev)
        if new and on_events:
            on_events(new)
        if any(e["event"] == "Stop" for e in new):
            s.drain(1.5)
            return True
        txt = strip(s.buf)
        if on_prompt and "Press Enter to confirm" in txt[-1500:] and time.time() - handled_prompt_at > 3:
            handled_prompt_at = time.time()
            on_prompt(txt[-1800:])
            s.buf = b""
    return False
