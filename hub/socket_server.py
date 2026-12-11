# -*- coding: utf-8 -*-
"""Agent Attention Hub — Unix DGRAM Socket Server.

Receives normalized JSON datagrams from hub-hook over a POSIX 0600 socket.
"""
import os
import json
import socket
import asyncio
from hub import config

class HubDatagramProtocol(asyncio.DatagramProtocol):
    def __init__(self, state_machine):
        self.state_machine = state_machine

    def datagram_received(self, data: bytes, addr):
        try:
            payload = json.loads(data.decode("utf-8"))
            asyncio.create_task(self.state_machine.handle_event(payload))
        except Exception as e:
            print(f"[SocketServer] Error parsing datagram: {e}")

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
