# -*- coding: utf-8 -*-
"""Agent Attention Hub — notification .desktop entry (template rendering, status, install).

GNOME Shell only keeps org.gtk.Notifications from app id org.agenthub.Hub if a matching
.desktop file exists, so the entry is shipped as a template and installed by ctl/install-desktop.
"""
import os
import subprocess

CTL_DIR = os.path.dirname(os.path.realpath(__file__))
TEMPLATE_PATH = os.path.join(CTL_DIR, "org.agenthub.Hub.desktop")
DESKTOP_NAME = "org.agenthub.Hub.desktop"

def apps_dir() -> str:
    return os.environ.get("AGENT_HUB_APPS_DIR") or os.path.expanduser("~/.local/share/applications")

def target_path() -> str:
    return os.path.join(apps_dir(), DESKTOP_NAME)

def resolve_mch() -> str:
    """~/.local/bin/mch if it is a symlink resolving to this checkout's ctl/mch, else ctl/mch itself."""
    mch = os.path.join(CTL_DIR, "mch")
    link = os.path.expanduser("~/.local/bin/mch")
    if os.path.islink(link) and os.path.realpath(link) == os.path.realpath(mch):
        return link
    return mch

def _exec_quote(path: str) -> str:
    """Quote per the Desktop Entry spec when the path has reserved characters."""
    if not any(c in path for c in " \t\"'\\<>~|&;$*?#()`"):
        return path
    escaped = "".join("\\" + c if c in '"`$\\' else c for c in path)
    return '"' + escaped + '"'

def render() -> str:
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        return f.read().replace("@MCH@", _exec_quote(resolve_mch()))

def status() -> str:
    """OK | MISSING | OUTDATED. Read-only."""
    try:
        with open(target_path(), "r", encoding="utf-8") as f:
            current = f.read()
    except FileNotFoundError:
        return "MISSING"
    except (OSError, UnicodeDecodeError):
        return "OUTDATED"
    return "OK" if current == render() else "OUTDATED"

def install() -> str:
    """Write the entry atomically (0644). Returns 'installed' | 'updated' | 'unchanged'."""
    st = status()
    if st == "OK":
        return "unchanged"
    os.makedirs(apps_dir(), exist_ok=True)
    path = target_path()
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    with open(fd, "w", encoding="utf-8") as f:
        f.write(render())
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    try:
        subprocess.run(["update-desktop-database", apps_dir()],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "installed" if st == "MISSING" else "updated"
