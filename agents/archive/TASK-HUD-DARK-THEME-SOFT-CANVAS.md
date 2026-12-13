# Task Specification: HUD Dark Theme Softening — Modern Slate Canvas & Card Elevation

**Target Components**: `hud/main.py`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Problem Statement & User Feedback

- **Background is Too Dark**: The pitch-black `#0c0d10` canvas feels harsh and creates extreme eye strain/contrast against bright text.
- **Goal**: Transition to a softer, modern dark slate palette (similar to GNOME Adwaita Dark / Carbon Gray 90, `#1e1f26`) with elevated cards (`#2b2c37` → `#23242e`) for balanced contrast and visual depth.

---

## 2. Detailed Technical Specifications

### 2.1 CSS Palette Adjustments (`hud/main.py`)

Replace `CUSTOM_CSS` in `hud/main.py`:

```css
/* Soft Modern Dark Slate Canvas */
window.background {
    background-color: #1e1f26;
}

/* HeaderBar subtle tint */
headerbar {
    background-color: #1a1b22;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

/* Spatial Agent Cards */
.spatial-card {
    background: linear-gradient(145deg, #2b2c37, #23242e);
    border-radius: 12px;
    border: 1px solid rgba(255, 255, 255, 0.10);
    padding: 10px 12px;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
    transition: all 120ms ease;
}

.spatial-card:hover {
    background: linear-gradient(145deg, #323340, #282935);
    border-color: #3584e4;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.5);
}

.card-dragging {
    opacity: 0.92;
    box-shadow: 0 14px 32px rgba(0, 0, 0, 0.6);
    border-color: #3584e4;
}

.card-waiting {
    border: 1.5px solid #e01b24;
    background: linear-gradient(145deg, rgba(224, 27, 36, 0.22), rgba(38, 22, 26, 0.95));
    box-shadow: 0 0 16px rgba(224, 27, 36, 0.35);
}

.card-working {
    border: 1.5px solid #3584e4;
    background: linear-gradient(145deg, rgba(53, 132, 228, 0.18), rgba(24, 30, 42, 0.95));
    box-shadow: 0 0 12px rgba(53, 132, 228, 0.25);
}

.card-done {
    border: 1.5px solid #26a269;
    background: linear-gradient(145deg, rgba(38, 162, 105, 0.15), rgba(22, 34, 28, 0.95));
}

/* Action Buttons */
.card-btn {
    min-width: 22px;
    min-height: 22px;
    border-radius: 6px;
    padding: 3px 6px;
    font-size: 0.9em;
}

.jump-btn-urgent {
    background-color: #e01b24;
    color: #ffffff;
    font-weight: bold;
}

.jump-btn-urgent:hover {
    background-color: #c01c28;
}

.dim-caption {
    font-size: 0.82em;
    opacity: 0.75;
}

/* Rich Monospace Terminal Peek Popover */
.terminal-peek-window {
    background: #181920;
    border: 1px solid #323340;
    border-radius: 10px;
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.7);
    padding: 12px;
}

.terminal-peek-header {
    font-family: "IBM Plex Mono", "Source Code Pro", monospace;
    font-size: 0.9em;
    font-weight: 600;
    color: #78a9ff;
    padding-bottom: 8px;
    border-bottom: 1px solid #2d2e3a;
    margin-bottom: 10px;
}

.terminal-peek-text,
.terminal-peek-text text {
    font-family: "IBM Plex Mono", "Source Code Pro", monospace;
    font-size: 0.96em;
    line-height: 1.45;
    color: #e0e2e8;
    background: transparent;
}
```

---

## 3. Mandatory Verification & Process Bounce

1. `python3 -m py_compile hud/main.py hud/window.py`
2. `kill -15 $(pgrep -f 'bin/mch') 2>/dev/null || true; sleep 0.2; /home/tomek/.local/bin/mch &`
3. Verify:
   - Canvas background is a soft dark slate (`#1e1f26`) instead of pitch black.
   - Cards have soft elevated contrast and readable borders.
