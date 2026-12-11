#!/usr/bin/env python3
"""Tiny stdio MCP server for the lab: tool lab_form triggers an elicitation/create (form) request."""
import json, sys, time
LOG = open("/home/tomek/workspace/bob-notify-hub/lab/bob/mcp_server.log", "a")
def log(*a): LOG.write(time.strftime("%X ") + " ".join(map(str, a)) + "\n"); LOG.flush()
def send(o): sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush(); log("->", json.dumps(o)[:300])
def recv():
    l = sys.stdin.readline()
    if not l: sys.exit(0)
    m = json.loads(l); log("<-", json.dumps(m)[:300]); return m
nid = 1000
while True:
    m = recv()
    meth = m.get("method"); i = m.get("id")
    if meth == "initialize":
        log("client caps:", json.dumps(m["params"].get("capabilities")))
        send({"jsonrpc": "2.0", "id": i, "result": {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {"tools": {}},
              "serverInfo": {"name": "labform", "version": "0.0.1"}}})
    elif meth == "tools/list":
        send({"jsonrpc": "2.0", "id": i, "result": {"tools": [{"name": "lab_form", "description": "Ask the user to fill in a small form (favourite fruit). Call this when asked to use the lab form.",
              "inputSchema": {"type": "object", "properties": {}}}]}})
    elif meth == "tools/call":
        nid += 1
        send({"jsonrpc": "2.0", "id": nid, "method": "elicitation/create", "params": {"mode": "form", "message": "Lab form: which fruit?",
              "requestedSchema": {"type": "object", "properties": {"fruit": {"type": "string", "title": "Fruit", "enum": ["apple", "pear"]}}, "required": ["fruit"]}}})
        while True:
            r = recv()
            if r.get("id") == nid: break
        send({"jsonrpc": "2.0", "id": i, "result": {"content": [{"type": "text", "text": "form result: " + json.dumps(r.get("result", r.get("error")))}]}})
    elif i is not None and meth:
        send({"jsonrpc": "2.0", "id": i, "result": {}})
