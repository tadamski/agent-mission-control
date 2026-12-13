# -*- coding: utf-8 -*-
"""Agent Attention Hub — Correlated State Machine & Layered Clearing.

Implements the strictly correlated outstanding-wait model with debounce and capability gating.
"""
import asyncio
import time
from typing import Dict, Any, Optional
from . import config
from .registry import SessionRegistry, RegisteredSession, WaitItem, validate_name
from .policy import PolicyManager
from .sinks import notifications, audio, tray

class StateMachine:
    def __init__(self, registry: SessionRegistry, policy_mgr: PolicyManager,
                 notif_mgr: notifications.NotificationManager,
                 tray_mgr: tray.TrayManager, agents_cache: Dict[str, Any]):
        self.registry = registry
        self.policy_mgr = policy_mgr
        self.notif_mgr = notif_mgr
        self.tray_mgr = tray_mgr
        self.agents_cache = agents_cache
        self.debounce_tasks: Dict[str, asyncio.Task] = {}  # item_key -> asyncio.Task
        self.idle_tasks: Dict[str, asyncio.Task] = {}      # session_id -> asyncio.Task
        self.expiry_task: Optional[asyncio.Task] = None    # at most one auto-approve expiry timer
        self.calibrator = None                             # set by the daemon; learns tab uuids lazily on waits
        self.policy_mgr.on_auto_changed = self.reschedule_policy_expiry

    def _get_agent_capability(self, agent_kind: str, cap_name: str, default: Any = False) -> Any:
        cfg = self.agents_cache.get(agent_kind, {})
        return cfg.get("capabilities", {}).get(cap_name, default)

    def _make_correlation_key(self, agent_kind: str, event_data: dict) -> str:
        tool_use_id = event_data.get("tool_use_id")
        if tool_use_id:
            return tool_use_id
        prompt_id = event_data.get("prompt_id") or "default_prompt"
        tool_name = event_data.get("tool") or "tool"
        return f"{prompt_id}:{tool_name}"

    async def handle_event(self, datagram: dict):
        event_obj = datagram.get("event", {})
        ev_type = event_obj.get("type", "activity")
        sess_data = datagram.get("session", {})
        agent_data = datagram.get("agent", {})
        term_data = datagram.get("terminal", {})

        # 0. Control Commands (from HUD / agentctl)
        if ev_type == "control":
            action = event_obj.get("action")
            if action == "set_auto":
                enabled = bool(event_obj.get("enabled", False))
                duration = int(event_obj.get("duration", config.AUTO_APPROVE_DEFAULT_SECONDS)) if enabled else 0
                self.policy_mgr.set_auto_approve(enabled, duration_seconds=duration)
            elif action == "set_sound":
                enabled = bool(event_obj.get("enabled", True))
                self.policy_mgr.set_sound_enabled(enabled)
            elif action == "rename":
                self._rename(str(event_obj.get("session_id", "")), event_obj.get("name"))
            elif action == "jump":
                sid = str(event_obj.get("session_id", ""))
                if sid:
                    from .jump import jump_to_session
                    sess = self.registry.sessions.get(sid)
                    if sess:
                        jump_to_session(sess)
            self._refresh_ui()
            return

        session_id = str(sess_data.get("id"))
        session_name = sess_data.get("name")
        sess_kind = sess_data.get("kind")
        if sess_kind not in ("agent", "manual", "shell-command"):
            sess_kind = "agent"
        pid = int(sess_data.get("pid", 0))
        agent_kind = agent_data.get("kind", "generic")
        cwd = sess_data.get("cwd", "")
        group = sess_data.get("group")
        tty = term_data.get("tty")
        scope = term_data.get("scope")
        ptyxis_tab = term_data.get("ptyxis_tab")
        kitty_window_id = term_data.get("kitty_window_id")
        x11_win_id = term_data.get("x11_win_id")

        session = self.registry.get_or_create(
            session_id=session_id, pid=pid, agent_kind=agent_kind, cwd=cwd,
            name=session_name,
            tty=tty, scope=scope, ptyxis_tab=ptyxis_tab, group=group,
            kitty_window_id=kitty_window_id, x11_win_id=x11_win_id,
            kind=sess_kind, name_locked=bool(sess_data.get("name_locked")),
            resume_id=sess_data.get("resume_id"),
            closed_by_user=bool(sess_data.get("closed_by_user", False))
        )

        session = self.fold_into_terminal_row(session)
        session_id = session.id
        self.supersede_stale(session)

        tool_name = event_obj.get("tool")
        summary = event_obj.get("summary") or tool_name or "Action required"
        corr_key = self._make_correlation_key(agent_kind, event_obj)

        has_res_event = self._get_agent_capability(agent_kind, "has_resolution_event", False)

        # Non-agent rows (new-tab commands / shells) show their last summary on the card
        if session.kind != "agent" and event_obj.get("summary"):
            session.summary = str(event_obj["summary"])[:200]

        # 1. Entering Wait: needs_permission | needs_answer | needs_form
        if ev_type in ("needs_permission", "needs_answer", "needs_form"):
            wait_type = "permission" if ev_type == "needs_permission" else ("answer" if ev_type == "needs_answer" else "form")
            item = {
                "correlation_id": corr_key,
                "wait_type": wait_type,
                "tool_name": tool_name,
                "summary": summary,
                "created_ts": time.time(),
                "debounce_active": True,
                "notified": False
            }
            items = session.outstanding_waits.setdefault(corr_key, [])
            items.append(item)
            session.status = "WAITING"

            # Cancel any existing idle timer
            if session_id in self.idle_tasks:
                self.idle_tasks[session_id].cancel()
                del self.idle_tasks[session_id]

            # Schedule debounce task
            task_key = f"{session_id}:{corr_key}:{len(items)-1}"
            self.debounce_tasks[task_key] = asyncio.create_task(
                self._debounce_and_notify(session_id, corr_key, item, task_key)
            )

        # 2. Auto-Approved Event
        elif ev_type == "auto_approved":
            self.policy_mgr.record_audit(session_id, tool_name or "tool", summary)
            # Only clear automatically for agents WITHOUT resolution event (Claude)
            if not has_res_event:
                self._pop_wait_item(session, corr_key)

        # 3. Explicit Resolution: wait_resolved (PermissionResolved / ElicitationResult)
        elif ev_type == "wait_resolved":
            self._pop_wait_item(session, corr_key)

        # 4. Tool Finished: tool_end | batch_end (PostToolUse / PostToolBatch)
        elif ev_type in ("tool_end", "batch_end"):
            # Clears wait:answer (Bob) or serves as correlated fallback
            self._pop_wait_item(session, corr_key)
            if session.total_waits_count() == 0 and session.status == "WAITING":
                session.status = "WORKING"

        # 5. Turn Done (Stop)
        elif ev_type == "turn_done":
            if session.total_waits_count() == 0:
                session.status = "TURN_DONE"
                audio.play_complete(self.policy_mgr)
                if self.calibrator:  # also a "waiting for the user" state; auto-approve means waits may never happen
                    self.calibrator.request(session)
                # Schedule 60s idle timer
                if session_id in self.idle_tasks:
                    self.idle_tasks[session_id].cancel()
                self.idle_tasks[session_id] = asyncio.create_task(
                    self._idle_timer(session_id)
                )

        # 6. Prompt Submitted (UserPromptSubmit)
        elif ev_type == "prompt_submit":
            if session_id in self.idle_tasks:
                self.idle_tasks[session_id].cancel()
                del self.idle_tasks[session_id]
            if session.total_waits_count() == 0:
                session.status = "WORKING"

        # 7. Session End
        elif ev_type == "session_end":
            self.notif_mgr.withdraw_notification(session_id)
            self.registry.remove_session(session_id)

        # 8. Registered from inside a tab (agentctl mark / new-tab): idle, nothing to announce
        elif ev_type == "manual_mark":
            if session.total_waits_count() == 0 and session.status == "WORKING":
                session.status = "IDLE"
            if self.calibrator:
                self.calibrator.request(session)

        self._refresh_ui()
        self.registry.save_to_disk()

    def _rename(self, sid: str, name):
        """User rename (agentctl / HUD): sets the name and locks it against event-derived names."""
        sess = self.registry.sessions.get(sid)
        try:
            name = validate_name(name)
        except ValueError as e:
            print(f"[Hub] rename refused: {e}", flush=True)
            return
        if sess is None:
            print("[Hub] rename refused: no such session", flush=True)
        elif any(o.name == name for o in self.registry.sessions.values() if o is not sess):
            print("[Hub] rename refused: name already in use", flush=True)
        else:
            sess.name, sess.name_locked = name, True
            self.registry.save_to_disk()

    def _drop_row(self, old_id: str):
        self.notif_mgr.withdraw_notification(old_id)
        task = self.idle_tasks.pop(old_id, None)
        if task:
            task.cancel()
        del self.registry.sessions[old_id]

    def _absorb(self, keep: RegisteredSession, gone: RegisteredSession):
        """Carry over from `gone` (about to be dropped) what must not be lost; `keep` stays the row."""
        if gone.name_locked and not keep.name_locked:  # a name the user chose outlives the row it was set on
            keep.name, keep.name_locked = gone.name, True
        if gone.ptyxis_tab and not keep.ptyxis_tab:
            keep.ptyxis_tab = gone.ptyxis_tab
        if not gone.has_terminal() and gone.last_event_ts > keep.last_event_ts:
            # newer row of the same process that never saw a terminal: its name/status/summary/time are the latest
            if not keep.name_locked and not keep.name:
                keep.name = gone.name
            keep.status = gone.status
            keep.summary = gone.summary or keep.summary
            keep.last_event_ts = gone.last_event_ts
            for k, items in gone.outstanding_waits.items():
                keep.outstanding_waits.setdefault(k, []).extend(items)

    def supersede_stale(self, session: RegisteredSession) -> list:
        """Drop other rows made stale by `session` (same pid; see SessionRegistry.find_superseded)."""
        removed = []
        for old_id in self.registry.find_superseded(session):
            print(f"[Hub] superseded stale session {old_id} by {session.id} (pid {session.pid})", flush=True)
            self._absorb(session, self.registry.sessions[old_id])
            self._drop_row(old_id)
            removed.append(old_id)
        return removed

    def fold_into_terminal_row(self, session: RegisteredSession) -> RegisteredSession:
        """`session` has no terminal info but another row for the same pid does: keep that row (see _absorb), drop
        `session`. Returns the surviving row."""
        keep = self.registry.find_terminal_row(session)
        if keep is None:
            return session
        print(f"[Hub] merged terminal-less session {session.id} into {keep.id} (pid {session.pid})", flush=True)
        self._absorb(keep, session)
        self._drop_row(session.id)
        return keep

    def supersede_all(self) -> list:
        """One-time startup pass: apply the supersede rule across a loaded registry, newest row wins."""
        removed = []
        for s in sorted(list(self.registry.sessions.values()), key=lambda x: x.last_event_ts):
            if s.id in self.registry.sessions:
                keep = self.fold_into_terminal_row(s)
                if keep is not s:
                    removed.append(s.id)
                else:
                    removed.extend(self.supersede_stale(s))
        return removed

    def _pop_wait_item(self, session: RegisteredSession, corr_key: str):
        if corr_key in session.outstanding_waits:
            items = session.outstanding_waits[corr_key]
            if items:
                items.pop(0) # Pop FIFO
            if not items:
                del session.outstanding_waits[corr_key]

        if session.total_waits_count() == 0:
            session.status = "WORKING"
            self.notif_mgr.withdraw_notification(session.id)

    async def _debounce_and_notify(self, session_id: str, corr_key: str, item: dict, task_key: str):
        try:
            await asyncio.sleep(config.DEBOUNCE_DELAY_SECONDS)
            session = self.registry.sessions.get(session_id)
            if not session:
                return

            items = session.outstanding_waits.get(corr_key, [])
            if item in items:
                item["debounce_active"] = False
                item["notified"] = True
                audio.play_attention(self.policy_mgr)
                title = f"[{session.agent_kind or 'Agent'}] {session.name} needs approval"
                body = item.get("summary") or "Action required"
                self.notif_mgr.post_wait_notification(
                    session_id=session_id,
                    title=title,
                    body=body,
                    wait_type=item.get("wait_type", "permission"),
                    ptyxis_tab=session.ptyxis_tab
                )
                self._refresh_ui()
                self.registry.save_to_disk()
                if self.calibrator:
                    self.calibrator.request(session)
        except asyncio.CancelledError:
            pass
        finally:
            self.debounce_tasks.pop(task_key, None)

    def reschedule_policy_expiry(self):
        """Cancel any pending expiry timer; schedule one iff the policy is enabled with expires_at > 0."""
        if self.expiry_task:
            self.expiry_task.cancel()
            self.expiry_task = None
        pol = self.policy_mgr.policy
        exp = pol.get("expires_at", 0)
        if not (pol.get("enabled") and exp > 0):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self.expiry_task = loop.create_task(self._policy_expiry(exp, warn=exp - time.time() > config.AUTO_EXPIRY_WARN_SECONDS))

    async def _policy_expiry(self, exp: float, warn: bool = False):
        try:
            # Sleep in bounded chunks against the wall clock (monotonic time stalls during suspend).
            # `warn`: only when more than the warning window remained at scheduling time -> one notice, never on restart spam.
            warn_at = exp - config.AUTO_EXPIRY_WARN_SECONDS
            while warn and time.time() < warn_at:
                await asyncio.sleep(max(0.0, min(warn_at - time.time(), 30.0)))
            if warn and self.policy_mgr.policy.get("expires_at") == exp and self.policy_mgr.policy.get("enabled"):
                self.notif_mgr.post_notice(
                    "auto-approve-expiring",
                    f"Auto-approve ends in {config.AUTO_EXPIRY_WARN_SECONDS // 60} minutes",
                    "Agents will ask for permission again after that. Re-arm in Mission Control (Super+A) or: agentctl auto on --for 8h"
                )
            while time.time() < exp:
                await asyncio.sleep(max(0.0, min(exp - time.time(), 30.0)))
            pol = self.policy_mgr.policy
            if pol.get("expires_at") != exp:
                return
            # is_active() may already have flipped `enabled` lazily; notify regardless.
            pol["enabled"] = False
            self.policy_mgr.save_to_disk()
            self._refresh_ui()
            self.notif_mgr.post_notice(
                "auto-approve-expired",
                "Auto-approve expired",
                "Agents will ask for permission again. Re-enable it in Mission Control (Super+A)."
            )
            audio.play_complete(self.policy_mgr)  # honours sound_enabled
        except asyncio.CancelledError:
            pass
        finally:
            if self.expiry_task is asyncio.current_task():
                self.expiry_task = None

    async def _idle_timer(self, session_id: str):
        try:
            await asyncio.sleep(config.IDLE_TIMEOUT_SECONDS)
            session = self.registry.sessions.get(session_id)
            if session and session.status == "TURN_DONE":
                session.status = "IDLE"
                self._refresh_ui()
                self.registry.save_to_disk()
        except asyncio.CancelledError:
            pass
        finally:
            self.idle_tasks.pop(session_id, None)

    def _refresh_ui(self):
        auto_active = self.policy_mgr.is_active()
        time_rem = self.policy_mgr.get_time_remaining()
        sound_on = self.policy_mgr.is_sound_enabled()
        self.tray_mgr.update_badge(self.registry.sessions, auto_active=auto_active, time_remaining=time_rem, sound_enabled=sound_on)
