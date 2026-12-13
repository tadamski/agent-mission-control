# -*- coding: utf-8 -*-
"""Agent Attention Hub — notification .desktop entry (template rendering, status, install).

GNOME Shell only keeps org.gtk.Notifications from app id org.agenthub.Hub if a matching
.desktop file exists, so the entry is shipped as a template and installed by ctl/install-desktop.
"""
import os
import subprocess

CTL_DIR = os.path.dirname(os.path.realpath(__file__))
APP_ID = "io.github.tadamski.AgentMissionControl"
DESKTOP_NAME = f"{APP_ID}.desktop"
TEMPLATE_PATH = os.path.join(CTL_DIR, DESKTOP_NAME)

def apps_dir() -> str:
    return os.environ.get("AGENT_HUB_APPS_DIR") or os.path.expanduser("~/.local/share/applications")

def target_path() -> str:
    return os.path.join(apps_dir(), DESKTOP_NAME)

def resolve_amc() -> str:
    """~/.local/bin/amc if it is a symlink resolving to this checkout's ctl/amc, else ctl/amc itself."""
    amc = os.path.join(CTL_DIR, "amc")
    link = os.path.expanduser("~/.local/bin/amc")
    if os.path.islink(link) and os.path.realpath(link) == os.path.realpath(amc):
        return link
    return amc

def _exec_quote(path: str) -> str:
    """Quote per the Desktop Entry spec when the path has reserved characters."""
    if not any(c in path for c in " \t\"'\\<>~|&;$*?#()`"):
        return path
    escaped = "".join("\\" + c if c in '"`$\\' else c for c in path)
    return '"' + escaped + '"'

def render() -> str:
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        return f.read().replace("@AMC@", _exec_quote(resolve_amc()))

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

def install_icons(icons_base: str = None) -> None:
    """Install Mission Control desktop and symbolic state icons into hicolor icon theme."""
    import shutil
    base = icons_base or os.path.expanduser("~/.local/share/icons/hicolor")
    scalable_dir = os.path.join(base, "scalable", "apps")
    symbolic_dir = os.path.join(base, "symbolic", "apps")
    os.makedirs(scalable_dir, exist_ok=True)
    os.makedirs(symbolic_dir, exist_ok=True)

    src_dir = os.path.join(os.path.dirname(CTL_DIR), "data", "icons")
    if not os.path.isdir(src_dir):
        return

    icon_map = {
        f"{APP_ID}.svg": scalable_dir,
        f"{APP_ID}-symbolic.svg": symbolic_dir,
        f"{APP_ID}-attention-symbolic.svg": symbolic_dir,
        f"{APP_ID}-busy-symbolic.svg": symbolic_dir,
    }
    for name, dst_dir in icon_map.items():
        src = os.path.join(src_dir, name)
        dst = os.path.join(dst_dir, name)
        if os.path.exists(src):
            shutil.copy2(src, dst)

    try:
        subprocess.run(["gtk4-update-icon-cache", "-f", "-t", base],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def install() -> str:
    """Write the entry atomically (0644) and install icons. Returns 'installed' | 'updated' | 'unchanged'."""
    install_icons()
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
