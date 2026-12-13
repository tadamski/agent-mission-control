# ARCHITECT-BOOTSTRAP.md — Agent Mission Control Extension Guide

> Guide for architect and implementer agents extending AMC with new agents, backends, or UI components.
> Standing rules: [`agents/AGENT-RULES.md`](AGENT-RULES.md:1).
> Live state: [`agents/CURRENT.md`](CURRENT.md:1).

---

## 1. Adding a New Agent Kind (e.g. `codewhisperer`, `aider`)

1. **Agent Definition File**:
   Create a TOML file in [`agents.d/`](../agents.d) (e.g. `agents.d/aider.toml`):
   ```toml
   [agent]
   kind = "aider"
   binary = "aider"
   description = "Aider AI Pair Programmer"
   ```
2. **Icon & Brand Texture**:
   Add vector SVG or PNG icon resolution in [`hud/icons.py`](../hud/icons.py).
3. **Resumption & Launch Handling**:
   In [`ctl/mch-tab`](../ctl/mch-tab), add any agent-specific `--resume` flag handling.
4. **Hook Integration**:
   Ensure the agent invokes [`hook/hub-hook`](../hook/hub-hook) with `SessionStart`, `PreToolUse`, `PermissionRequest`, `UserPromptSubmit`, and `SessionEnd`.

---

## 2. Testing Your Changes

Always add unit tests in [`lab/`](../lab) for new methods or features:
```bash
python3 -m unittest discover -s lab -p "test_*.py"
```
Ensure all tests pass before proposing or committing changes.
