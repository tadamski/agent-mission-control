# Task Specification: HUD Live Peek Focus & Default Bottom Scroll

**Target Components**: `hud/window.py`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Problem Statement & User Feedback

1. **Information Density**:
   - The user only wants to see the **latest User Prompt** and **latest Agent Reply** (plus active tool execution or pending approval if applicable). Subprocess lists and secondary noise should not crowd out the dialogue.
2. **Default Scroll Position**:
   - The peek popover currently opens scrolled to the top.
   - It should **start at the bottom by default** (like `tail -f`) so the newest dialogue is immediately visible, with the user able to scroll up to review earlier text.

---

## 2. Detailed Technical Specifications

### 2.1 Content Focus (`hud/window.py`)

In `build_live_peek_content(sdata: dict) -> Tuple[str, str]`:
- Format:
  ```
  [AGENT] Session Name · PID · TTY
  📁 /path/to/cwd
  ● Agent Status: WORKING / WAITING / TURN_DONE

  [If Pending Approval:]
  ⚠️ PENDING USER APPROVAL:
    ▶ Tool: execute_command
      Args: git push

  💬 Latest User Prompt:
    "user prompt text here..."

  🤖 Latest Agent Reply:
    "agent reply text here..."

  [If Active Tool Running:]
  ⚙️ Active Tools: execute_command, read_file
  ```

---

### 2.2 Default Scroll-to-Bottom (`hud/window.py`)

In `SpatialCardWidget`:
1. Save reference `self.peek_scroller = scroller`.
2. In `_show_peek(self)` and `_fill_peek(self, sdata)`:
   ```python
   def _scroll_peek_to_bottom(self):
       buf = self.peek_view.get_buffer()
       end_iter = buf.get_end_iter()
       mark = buf.create_mark("end_mark", end_iter, False)
       self.peek_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)
       adj = self.peek_scroller.get_vadjustment()
       if adj:
           adj.set_value(adj.get_upper() - adj.get_page_size())
       return False

   def _show_peek(self):
       self._fill_peek(self.sdata)
       self.peek_popover.popup()
       GLib.idle_add(self._scroll_peek_to_bottom)
   ```

---

## 3. Mandatory Verification & Process Bounce

1. `python3 -m py_compile hud/window.py hud/main.py`
2. `kill -15 $(pgrep -f 'bin/mch') 2>/dev/null || true; sleep 0.2; /home/tomek/.local/bin/mch &`
3. Verify:
   - Popover opens scrolled to the very bottom with the latest turn visible.
   - User can scroll up freely with the mouse wheel.
