# -*- coding: utf-8 -*-
"""Agent Attention Hub — TOML Cache Compiler.

Parses agents.d/*.toml using tomllib and compiles agents-cache.json (mode 0600).
"""
import os
import json
import tomllib
from . import config

def compile_agents_cache() -> dict:
    os.makedirs(config.HUB_RUNTIME_DIR, exist_ok=True)
    cache = {}
    if os.path.exists(config.AGENTS_DIR):
        for fname in os.listdir(config.AGENTS_DIR):
            if fname.endswith(".toml"):
                path = os.path.join(config.AGENTS_DIR, fname)
                try:
                    with open(path, "rb") as f:
                        data = tomllib.load(f)
                    kind = data.get("agent", {}).get("kind") or os.path.splitext(fname)[0]
                    cache[kind] = data
                except Exception as e:
                    print(f"[Hub] Error parsing {path}: {e}")

    # Atomic write with 0600 mode
    tmp_path = config.AGENTS_CACHE_PATH + ".tmp"
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(fd, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2)
    os.replace(tmp_path, config.AGENTS_CACHE_PATH)
    return cache
