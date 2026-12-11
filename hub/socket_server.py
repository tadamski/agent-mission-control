# -*- coding: utf-8 -*-
"""Agent Attention Hub — Unix DGRAM Socket Server.

Receives normalized JSON datagrams from hub-hook over a POSIX 0600 socket.
"""
import os
import json
import time
import socket
import random
import asyncio
from hub import config

_last_drop_log_ts = 0.0

def _log_dropped_datagram():
    global _last_drop_log_ts
    now = time.time()
    if now - _last_drop_log_ts >= 10.0:
        _last_drop_log_ts = now
        print("[SocketServer] dropped malformed datagram", flush=True)

class HubDatagramProtocol(asyncio.DatagramProtocol):
    last_nonce = None

    def __init__(self, state_machine):
        self.state_machine = state_machine

    def datagram_received(self, data: bytes, addr):
        try:
            payload = json.loads(data.decode("utf-8"))
        except Exception:
            _log_dropped_datagram()
            return

        if not isinstance(payload, dict):
            _log_dropped_datagram()
            return

        event = payload.get("event")
        if not isinstance(event, dict):
            _log_dropped_datagram()
            return

        event_type = event.get("type")
        if not isinstance(event_type, str):
            _log_dropped_datagram()
            return

        # Handle ping FIRST, before anything else: record nonce and return without reaching state machine
        if event_type == "ping":
            HubDatagramProtocol.last_nonce = event.get("nonce")
            return

        # For every type except control and ping, session.id must be non-empty string and session.pid must be int > 0
        if event_type != "control":
            session = payload.get("session")
            if not isinstance(session, dict):
                _log_dropped_datagram()
                return

            sid = session.get("id")
            if not isinstance(sid, str) or not sid:
                _log_dropped_datagram()
                return

            spid = session.get("pid")
            if isinstance(spid, bool) or not isinstance(spid, int) or spid <= 0:
                _log_dropped_datagram()
                return

        try:
            asyncio.create_task(self.state_machine.handle_event(payload))
        except Exception as e:
            print(f"[SocketServer] Error creating event task: {e}")

async def start_socket_server(state_machine) -> asyncio.DatagramTransport:
    os.makedirs(config.HUB_RUNTIME_DIR, exist_ok=True)
    sock_path = config.SOCKET_PATH

    if os.path.exists(sock_path):
        try:
            os.remove(sock_path)
        except OSError:
            pass

    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    sock.bind(sock_path)
    sock.setblocking(False)

    try:
        os.chmod(sock_path, 0o600)
    except Exception as e:
        print(f"[SocketServer] Could not chmod 0600 on {sock_path}: {e}")

    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: HubDatagramProtocol(state_machine),
        sock=sock
    )

    return transport

async def ensure_listening(state_machine, transport: asyncio.DatagramTransport, timeout: float = 0.5) -> asyncio.DatagramTransport:
    try:
        nonce = random.randint(1, 2**31 - 1)
        HubDatagramProtocol.last_nonce = None

        payload = {
            "schema_version": 2,
            "event": {
                "type": "ping",
                "nonce": nonce
            }
        }
        data = json.dumps(payload).encode("utf-8")

        client_sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            client_sock.sendto(data, config.SOCKET_PATH)
        finally:
            client_sock.close()

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if HubDatagramProtocol.last_nonce == nonce:
                return transport
            await asyncio.sleep(0.02)
    except Exception:
        pass

    print("[Hub] hub.sock not reachable, rebinding", flush=True)
    if transport is not None:
        try:
            transport.close()
        except Exception:
            pass

    try:
        new_transport = await start_socket_server(state_machine)
        return new_transport
    except Exception as e:
        print(f"[Hub] Error rebinding socket server: {e}")
        return transport
