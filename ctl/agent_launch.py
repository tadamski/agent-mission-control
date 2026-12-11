# -*- coding: utf-8 -*-
"""Agent Attention Hub — Launch Agent Window Helper."""
import os
import sys
from . import agent_launch_impl

def launch_session(name: str = None, agent: str = "bob", cwd: str = None, command: str = None) -> int:
    return agent_launch_impl.launch_session(name=name, agent=agent, cwd=cwd, command=command)
