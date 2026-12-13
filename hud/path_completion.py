# -*- coding: utf-8 -*-
"""Directory path tab-completion helper for GTK text entries."""
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class CompletionResult:
    """Structured result of a directory completion query.

    completed_text: Full path if a unique match or a longer common prefix was
        found; None when the text cannot be extended.
    candidates: Matching directory names, each with a trailing '/', sorted.
    parent_dir_display: The typed parent portion (up to and including the last
        '/'), so ``parent_dir_display + candidate`` is a full path.
    """
    completed_text: Optional[str] = None
    candidates: List[str] = field(default_factory=list)
    parent_dir_display: str = ""


def _common_prefix(strings: List[str]) -> str:
    """Return the longest common prefix of a list of strings."""
    if not strings:
        return ""
    first, last = min(strings), max(strings)
    i = 0
    while i < len(first) and i < len(last) and first[i] == last[i]:
        i += 1
    return first[:i]


def get_directory_completion_state(current_text: str) -> CompletionResult:
    """Given a partial directory path string, returns structured completion data.

    - Preserves ~/ prefix if present.
    - Unique match: completed_text ends with a trailing '/'.
    - Multiple matches: completed_text is the longest common prefix (or None if
      it does not extend the text) and all candidates are listed.
    - Empty text, '~' and '~/' use convenience shortcuts and list no candidates.
    """
    if not current_text or not current_text.strip():
        workspace = os.path.expanduser("~/workspace")
        return CompletionResult("~/workspace/" if os.path.isdir(workspace) else "~/")

    current_text = current_text.strip()
    if current_text == "~":
        if os.path.isdir(os.path.expanduser("~")):
            return CompletionResult("~/")
        return CompletionResult()

    if current_text == "~/" and os.path.isdir(os.path.expanduser("~/workspace")):
        return CompletionResult("~/workspace/")

    expanded = os.path.expanduser(current_text)

    # Determine parent directory and search prefix
    if current_text.endswith(os.sep):
        parent_dir = expanded
        prefix = ""
        parent_display = current_text
    else:
        parent_dir = os.path.dirname(expanded) or "."
        prefix = os.path.basename(expanded)
        parent_display = current_text[:current_text.rfind(os.sep) + 1]

    if not os.path.isdir(parent_dir):
        return CompletionResult()

    try:
        names = []
        for entry in os.scandir(parent_dir):
            if not entry.is_dir(follow_symlinks=True):
                continue
            name = entry.name
            if not prefix.startswith(".") and name.startswith("."):
                continue
            if name.startswith(prefix):
                names.append(name)
    except OSError:
        return CompletionResult()

    if not names:
        return CompletionResult()

    names.sort()
    candidates = [n + os.sep for n in names]

    if len(names) == 1:
        completed_text = parent_display + candidates[0]
    else:
        common = _common_prefix(names)
        completed_text = parent_display + common if common and common != prefix else None

    return CompletionResult(completed_text, candidates, parent_display)


def complete_directory_path(current_text: str) -> Optional[str]:
    """Given a partial directory path string, returns the completed path.

    - Preserves ~/ prefix if present.
    - Appends trailing '/' on unique directory match.
    - Resolves to longest common prefix if multiple matches exist.
    """
    return get_directory_completion_state(current_text).completed_text


def _rank_directories(current_text: str):
    """Return (display_base, ranked directory names) for the fuzzy quick-pick."""
    text = (current_text or "").strip()
    if text == "~":
        text = "~/"
    if not text:
        workspace = os.path.expanduser("~/workspace")
        if os.path.isdir(workspace):
            scan_dir, base_display = workspace, "~/workspace/"
        else:
            scan_dir, base_display = os.path.expanduser("~"), "~/"
        prefix = ""
    else:
        expanded = os.path.expanduser(text)
        if text.endswith(os.sep):
            scan_dir, base_display, prefix = expanded, text, ""
        else:
            scan_dir = os.path.dirname(expanded) or "."
            base_display = text[:text.rfind(os.sep) + 1]
            prefix = os.path.basename(expanded).lower()

    try:
        names = [e.name for e in os.scandir(scan_dir) if e.is_dir(follow_symlinks=True)]
    except OSError:
        return base_display, []

    ranked = []
    for name in names:
        if name.startswith(".") and not prefix.startswith("."):
            continue
        lowered = name.lower()
        if not prefix:
            ranked.append((0, name))
        elif prefix in lowered:
            ranked.append((0 if lowered.startswith(prefix) else 1, name))
        else:
            chars = iter(lowered)
            if all(c in chars for c in prefix):
                ranked.append((2, name))
    ranked.sort()
    return base_display, [name for _, name in ranked]


def find_matching_directories(current_text: str, max_results: int = 12) -> List[str]:
    """Directories in the typed parent folder matching the typed name by
    substring (starts-with first) or fuzzy character sequence.

    Returns display paths (``~/`` preserved) with a trailing '/'.
    """
    base_display, names = _rank_directories(current_text)
    return [base_display + n + os.sep for n in names[:max_results]]


def recent_workspaces(sessions: Dict[str, Any], limit: int = 4) -> List[str]:
    """Most recently active, still existing session working directories as
    display paths (``~/`` collapsed) with a trailing '/'."""
    home = os.path.expanduser("~")
    ordered = sorted(sessions.values(), key=lambda s: s.get("last_event_ts") or 0, reverse=True)
    result: List[str] = []
    for sess in ordered:
        cwd = (sess.get("cwd") or "").rstrip(os.sep)
        if not cwd or not os.path.isdir(cwd):
            continue
        if cwd == home or cwd.startswith(home + os.sep):
            cwd = "~" + cwd[len(home):]
        path = cwd + os.sep
        if path not in result:
            result.append(path)
        if len(result) >= limit:
            break
    return result
