#!/usr/bin/env python3
"""Compact view of events.jsonl: python3 showev.py [start_index] [--full]"""
import json, sys
a = [x for x in sys.argv[1:] if not x.startswith("--")]
start = int(a[0]) if a else 0
full = "--full" in sys.argv
rs = [json.loads(l) for l in open("/home/tomek/workspace/bob-notify-hub/lab/bob/events.jsonl")]
base = rs[start]["ts"] if rs[start:] else 0
for i, r in enumerate(rs[start:], start):
    p = dict(r["payload"])
    for k in ("session_id", "cwd", "hook_event_name"):
        p.pop(k, None)
    s = json.dumps(p, ensure_ascii=False)
    if not full and len(s) > 400:
        s = s[:400] + "…"
    print(f"[{i}] +{r['ts'] - base:7.3f}s {r['iso']} {r['event']:<19} ctl={r['control_applied']} {s}")
