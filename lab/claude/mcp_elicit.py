#!/usr/bin/env python3
import sys, json
def send(o): sys.stdout.write(json.dumps(o)+"\n"); sys.stdout.flush()
def recv():
    l = sys.stdin.readline()
    return json.loads(l) if l else None
while True:
    m = recv()
    if m is None: break
    meth = m.get("method"); i = m.get("id")
    if meth == "initialize":
        send({"jsonrpc":"2.0","id":i,"result":{"protocolVersion":m["params"].get("protocolVersion","2025-06-18"),"capabilities":{"tools":{}},"serverInfo":{"name":"lab","version":"0"}}})
    elif meth == "tools/list":
        send({"jsonrpc":"2.0","id":i,"result":{"tools":[{"name":"ask_name","description":"Ask the user for a username via elicitation","inputSchema":{"type":"object","properties":{}}}]}})
    elif meth == "tools/call":
        send({"jsonrpc":"2.0","id":"el1","method":"elicitation/create","params":{"message":"Please provide your username","requestedSchema":{"type":"object","properties":{"username":{"type":"string","title":"Username"}},"required":["username"]}}})
        while True:
            r = recv()
            if r is None: sys.exit(0)
            if r.get("id") == "el1": break
        send({"jsonrpc":"2.0","id":i,"result":{"content":[{"type":"text","text":"elicitation result: "+json.dumps(r.get("result"))}]}})
    elif i is not None:
        send({"jsonrpc":"2.0","id":i,"result":{}})
