# -*- coding: utf-8 -*-
"""Agent Attention Hub — Canberra Audio Sink with Mute Control."""
import subprocess
import shutil
from typing import Optional

CANBERRA_CMD = shutil.which("canberra-gtk-play")

def play_attention(policy_mgr=None):
    if policy_mgr and not policy_mgr.is_sound_enabled():
        return
    if CANBERRA_CMD:
        try:
            subprocess.Popen([CANBERRA_CMD, "-i", "window-attention", "-d", "Agent Attention Hub"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

def play_complete(policy_mgr=None):
    if policy_mgr and not policy_mgr.is_sound_enabled():
        return
    if CANBERRA_CMD:
        try:
            subprocess.Popen([CANBERRA_CMD, "-i", "complete", "-d", "Agent Attention Hub"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
