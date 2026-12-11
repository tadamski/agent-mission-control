#!/usr/bin/env python3
"""Summarise escape sequences in a raw capture."""
import re, sys, collections
for p in sys.argv[1:]:
    d = open(p, "rb").read()
    print("==", p, len(d), "bytes")
    osc = re.findall(rb"\x1b\](.*?)(?:\x07|\x1b\\)", d, re.S)
    print(" OSC count:", len(osc), collections.Counter(o[:40] for o in osc).most_common(12))
    print(" BEL (0x07) total:", d.count(b"\x07"), "| BEL outside OSC:", re.sub(rb"\x1b\].*?(?:\x07|\x1b\\)", b"", d, flags=re.S).count(b"\x07"))
    priv = re.findall(rb"\x1b\[\?([0-9;]+)([hl])", d)
    print(" private modes:", collections.Counter((a.decode() + b.decode()) for a, b in priv).most_common(20))
    kb = re.findall(rb"\x1b\[[>=<][0-9;]*u", d)
    print(" kitty-kbd seq:", collections.Counter(kb).most_common(5))
    for q in (rb"\x1b\[6n", rb"\x1b\[c", rb"\x1b\[>q", rb"\x1b\[\?u", rb"\x1b\[\?1004h", rb"\x1b\[22;[012]t", rb"\x1b\[23;[012]t"):
        n = len(re.findall(q, d))
        if n: print("  ", q.decode(), n)
    for o in osc[:10]:
        print("  OSC sample:", o[:80])
