# Agent Mission Control (`amc`)

[![Platform: Linux](https://img.shields.io/badge/Platform-Linux%20(Fedora%20%2F%20GNOME)-blue.svg)](#)
[![UI: GTK4 / Libadwaita](https://img.shields.io/badge/UI-GTK4%20%2F%20Libadwaita-purple.svg)](#)
[![Terminal: Ptyxis](https://img.shields.io/badge/Terminal-Ptyxis%20Native-teal.svg)](#)
[![Agents: Bob & Claude](https://img.shields.io/badge/Agents-IBM%20Bob%20%7C%20Claude%20Code-orange.svg)](#)

**Agent Mission Control (`amc`)** is a native Linux desktop HUD and spatial attention hub for developers running multiple AI coding agents (IBM Bob, Claude Code) and interactive terminal shells across workspaces.

---

## 🖥️ Visual Interface

![Agent Mission Control HUD](data/amc-screenshot.png)

```text
┌────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│  [+ New Session]  [↺ Restore]  [🔔]                               Auto-Approve  [● ON ] [Until disarmed ▾]  — □ ✕  │
├────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                                                        │
│   ┌───────────────────────────────┐     ┌───────────────────────────────┐     ┌───────────────────────────────┐        │
│   │ ⚙️                     [BOB] ✕ │     │ ⚠️                  [CLAUDE] ✕ │     │ ✓                    [SHELL] ✕ │        │
│   │ hub implementers              │     │ hub oracle                    │     │ wildfly testsuite             │        │
│   │                               │     │ ⚠️ [PERMISSION] edit file...   │     │ ⚙️ mvn clean test             │        │
│   │                    ✏️ 📁 👁️ 🚀 │     │                    ✏️ 📁 👁️ 🚀 │     │                    ✏️ 📁 👁️ 🚀 │        │
│   └───────────────────────────────┘     └───────────────┬───────────────┘     └───────────────────────────────┘        │
│                                                         │                                                              │
│                                           ┌─────────────┴────────────────────────────────────────────────┐             │
│                                           │ [CLAUDE] hub oracle  ·  PID 215704  ·  pts/2                 │             │
│                                           │ 📁 /home/tomek/workspace/bob-notify-hub                   ✕ │             │
│                                           ├──────────────────────────────────────────────────────────────┤             │
│                                           │ 💬 Latest User Prompt:                                       │             │
│                                           │   "Design the Chrome-style crash recovery state machine"     │             │
│                                           │                                                              │             │
│                                           │ 🤖 Latest Agent Reply:                                       │             │
│                                           │   "Let's review the five gating invariants in canvas.json..."│             │
│                                           │                                                              │             │
│                                           │ ⚙️ Active Tools: apply_diff, execute_command                 │             │
│                                           │ ▶ [16:42:10] Tool started: apply_diff (hud/window.py)        │             │
│                                           │ ⚠️ [16:42:11] Permission requested: file edit                │             │
│                                           └──────────────────────────────────────────────────────────────┘             │
│                                                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### Card Anatomy
```text
┌──────────────────────────────────────────────────────────┐
│  [State Indicator]               [Brand Icon] [Close ✕]  │  ← Top Row: Status emblem (⚙️/⚠️/✓) & tab close
│  Session Name Label (Full-Width)                         │  ← Middle Row: Unconstrained title text
│  Status / Permission Subtitle     [✏️] [📁] [👁️] [🚀]    │  ← Bottom Row: Live info & 1-click jump/peek
└──────────────────────────────────────────────────────────┘
```

---

## 🚀 Key Features

- **Freeform 2D Spatial Canvas**: Arrange your active agent sessions and terminals across a smooth, persistent 2D grid. Cards automatically find non-overlapping slots and remember their exact `(x, y)` coordinates.
- **1-Click Native Tab Jumping**: Click **🚀** to immediately focus and switch directly to the exact Ptyxis terminal tab running that session via AT-SPI and D-Bus.
- **Live Peek Activity Inspector**: Click **👁️** on any card to inspect live agent thoughts, latest user prompts, active tool calls, and foreground shell commands without switching windows.
- **Chrome-Style Session Restore & Crash Recovery**: Reopen previous sessions after terminal crashes or reboots directly into their prior conversations (`bob --resume <task_id>`, `claude --resume <uuid>`) and verified working directories, with strictly zero command re-execution for shells.
- **Global Auto-Approve & Sound Policy**: Toggle unattended auto-approvals for permission requests with configurable durations (15m, 30m, 1h, 8h, or infinite) and sound alerts.
- **Fast Fuzzy Directory Autocomplete**: When creating a new session (`Ctrl+N`), enjoy instant fuzzy path completion and recent workspace suggestions.

---

## 📐 Architecture & Data Flow

```mermaid
flowchart TD
    subgraph Terminals [Ptyxis Terminal Tabs]
        Bob[IBM Bob: mch-tab]
        Claude[Claude Code: mch-tab]
        Shell[Interactive Bash: mch-tab]
    end

    subgraph Shim [Fast Hook Shim]
        Hook[hub-hook / agent callbacks]
    end

    subgraph Daemon [Hub Daemon: agent-hub.service]
        Socket[(hub.sock)]
        Reconciler[Liveness Reconciler]
        Calibrator[AT-SPI & Scope Calibrator]
        Registry[registry.json]
    end

    subgraph GUI [Mission Control HUD: amc]
        Canvas[2D Spatial Gtk.Fixed Canvas]
        Peek[Live Activity Peek Inspector]
        Restore[Chrome-Style Crash Recovery Banner]
    end

    Terminals -->|Events| Hook
    Hook -->|UNIX Datagram| Socket
    Socket --> Daemon
    Reconciler --> Registry
    Calibrator --> Registry
    Registry --> GUI
    Canvas -->|1-Click Jump| Terminals
    Peek -.->|Direct Inspect| DB[(bob.db / claude sessions)]
```

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| **`Ctrl+N`** | Open **New Session** dialog (Bob, Claude, Shell with fuzzy CWD autocomplete) |
| **`Ctrl+Shift+R`** | Open **Restore Previous Sessions** dialog |
| **`F11`** | Toggle Fullscreen |
| **`Escape`** | Close Peek popover or dismiss dialogs |

---

## 🛠️ Quickstart & Installation

### 1. Prerequisites
- **OS**: Fedora 40+ / Linux with GNOME 45+
- **Terminal**: [Ptyxis](https://gitlab.gnome.org/chergert/ptyxis) (default terminal on Fedora 41+)
- **Dependencies**: Python 3.11+, PyGObject, GTK4, Libadwaita

### 2. Enable User Daemon Service
```bash
# Link user systemd service unit
mkdir -p ~/.config/systemd/user
ln -sf $(pwd)/systemd/agent-hub.service ~/.config/systemd/user/agent-hub.service

# Start and enable daemon
systemctl --user daemon-reload
systemctl --user enable --now agent-hub.service
```

### 3. Install CLI & Launch AMC
```bash
# Add CLI tools to your user path
mkdir -p ~/.local/bin
ln -sf $(pwd)/ctl/amc ~/.local/bin/amc
ln -sf $(pwd)/ctl/agentctl ~/.local/bin/agentctl

# Launch AMC GUI
amc
```

---

## 🧪 Testing

Run the automated unit test suite:
```bash
python3 -m unittest discover -s lab -p "test_*.py"
```

---

## 📖 Agent Working Memory

This repository follows the structured agent memory convention. Autonomous AI agents working on this codebase must consult:
- **`AGENTS.md`**: Top-level pointer to agent working memory.
- **`agents/AGENT-RULES.md`**: Standing rules and invariants.
- **`agents/CURRENT.md`**: Live component map and project state.
- **`agents/STATE.md`**: Architectural decisions and mental model.
