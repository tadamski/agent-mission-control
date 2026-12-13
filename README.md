# Agent Mission Control (`amc`)

**Agent Mission Control (`amc`)** is a native GNOME Wayland spatial mission control and attention orchestrator for developers running multiple AI coding agents (**IBM Bob**, **Claude Code**, Codex) and interactive build/test shells across terminal tabs (**Ptyxis**, GNOME Terminal).

![Agent Mission Control](data/icons/io.github.tadamski.AgentMissionControl.svg)

---

## Features

- **Spatial 2D Canvas (`amc`)**: Maximized dark slate spatial canvas where every active AI agent and running shell command is an interactive, draggable live card with persistent coordinates.
- **Attention Badging & Spinners**: Instantly distinguishes between working agents (active blue border + live spinner), pending permission requests / user questions (pulsing warning border), and finished tasks (green checkmark).
- **1-Click Native Wayland Tab Jumping**: Single-click focus into specific Ptyxis tabs and windows over DBus / AT-SPI without terminal multiplexers (no tmux/zellij interception).
- **Rich Monospace Terminal & Thought Peek**: Inspect live conversation history (latest user prompts, agent internal reasoning, tool calls) and active process tree diagnostics (`mvn`, `cargo`, `gradle`, etc.).
- **Session Layout Manifest & Restore**: Versioned manifest (`~/.config/agent-hub/canvas.json`) supporting explicit, staggered 1-click restoration of your entire multi-agent workspace after system reboots.
- **Auto-Approve Guard & Time-Boxing**: Global policy switch to auto-approve routine tool actions during unattended batch runs.
- **GNOME Shell Integration**: Global `<Super>a` keybinding, top-bar indicator, and shape-encoded Adwaita symbolic tray states.

---

## Quick Start

### 1. Launch Mission Control
```bash
amc
```
*(Or press `<Super>a` anywhere on GNOME Wayland)*

### 2. Open a New Managed Agent Tab
```bash
agentctl new-tab --name "Outside cluster spike" --cwd ~/workspace/project --agent bob
agentctl new-tab --name "Review API schema" --cwd ~/workspace/project --agent claude
agentctl new-tab --name "Integration tests" --cwd ~/workspace/project --cmd "mvn clean test"
```

### 3. Restore Saved Layout
Click **↺ Restore Layout** in the header bar to preview and sequentially restore all saved workspace sessions.

---

## Application Identity & Architecture

- **Application ID**: `io.github.tadamski.AgentMissionControl`
- **CLI Executable**: `amc` (with legacy `mch` transition symlink)
- **Desktop Entry**: `~/.local/share/applications/io.github.tadamski.AgentMissionControl.desktop`
- **Icons**:
  - `data/icons/io.github.tadamski.AgentMissionControl.svg` (128×128 Adwaita app icon)
  - `data/icons/io.github.tadamski.AgentMissionControl-symbolic.svg` (16×16 Idle state)
  - `data/icons/io.github.tadamski.AgentMissionControl-attention-symbolic.svg` (16×16 Attention required)
  - `data/icons/io.github.tadamski.AgentMissionControl-busy-symbolic.svg` (16×16 Working state)
