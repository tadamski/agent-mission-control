#!/usr/bin/env bash
# Agent Attention Hub — Automatic Shell Tab Integration Hook
# Sourced in interactive bash sessions to auto-register tabs with MCH.

if [[ -n "$PS1" && -z "$AGENT_HUB_SESSION" && -n "$XDG_RUNTIME_DIR" ]]; then
    _mch_sock="$XDG_RUNTIME_DIR/agent-hub/hub.sock"

    if [[ -S "$_mch_sock" ]]; then
        _mch_pid=$$
        _mch_sid="shell-$_mch_pid"
        _mch_name="shell-$(basename "$PWD")-$_mch_pid"

        _mch_scope=$(grep ptyxis-spawn /proc/self/cgroup 2>/dev/null | cut -d: -f3)

        _mch_send() {
            local ev_type="$1"
            local summary="$2"
            python3 -c "
import socket, json, time, os, sys
sock_path = '$XDG_RUNTIME_DIR/agent-hub/hub.sock'
if not os.path.exists(sock_path):
    sys.exit(0)
cwd = os.getcwd()
payload = {
    'schema_version': 2,
    'ts': time.time(),
    'agent': {'kind': 'manual', 'version': None},
    'session': {
        'id': '$_mch_sid',
        'pid': $_mch_pid,
        'name': '$_mch_name',
        'name_locked': False,
        'kind': 'manual',
        'group': 'default',
        'cwd': cwd,
        'project_name': os.path.basename(cwd)
    },
    'terminal': {
        'tty': os.readlink('/proc/self/fd/0') if os.path.exists('/proc/self/fd/0') else None,
        'scope': '$_mch_scope' if '$_mch_scope' else None,
        'ptyxis_tab': os.environ.get('PTYXIS_TAB')
    },
    'event': {'type': '$ev_type', 'tool': None, 'summary': '$summary'}
}
s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
try:
    s.sendto(json.dumps(payload).encode('utf-8'), sock_path)
finally:
    s.close()
" 2>/dev/null || true
        }

        # Initial Registration on Shell Startup
        _mch_send "manual_mark" "Interactive shell"

        # PROMPT_COMMAND hook for command status
        _mch_prompt_hook() {
            local rc=$?
            local sum="idle"
            if [[ $rc -ne 0 ]]; then
                sum="command failed (exit $rc)"
            fi
            _mch_send "activity" "$sum"
        }

        PROMPT_COMMAND="_mch_prompt_hook${PROMPT_COMMAND:+; $PROMPT_COMMAND}"

        # Cleanup on shell exit
        trap '_mch_send "session_end" "closed"' EXIT
    fi
fi
