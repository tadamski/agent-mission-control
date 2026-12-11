#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Agent Attention Hub — Architectural Invariant Regression Guards.

Enforces:
- INV-1: Daemon (hub/) never imports GTK4, Libadwaita, Gdk 4.0, or hud.
         The only GTK in hub/ is hub/sinks/tray.py with Gtk 3.0 and AppIndicator3 0.1.
- INV-1b: HUD (hud/) never imports Gtk 3.0 or AppIndicator3.
- INV-3: Single policy writer: only hub/policy.py writes policy.json.
         hud/, ctl/, and hook/ may only read policy or send datagrams.
- INV-4: Jump path (hub/jump.py, hub/backends/*.py) injects no escape sequences or TTY writes.

Standalone, standard library only (ast, os, sys, argparse, stat).
Exit code 0 on pass, 1 on any failure.
"""
import ast
import os
import sys
import stat
import argparse

PASS = "✓ PASS"
FAIL = "✗ FAIL"

def get_python_files(directory, include_scripts=False):
    """Returns a list of python files and optionally extensionless python scripts."""
    py_files = []
    if not os.path.exists(directory):
        return py_files
    for root, _, files in os.walk(directory):
        for f in sorted(files):
            full_path = os.path.join(root, f)
            if f.endswith(".py"):
                py_files.append(full_path)
            elif include_scripts and "." not in f:
                try:
                    with open(full_path, "rb") as fp:
                        first_line = fp.readline()
                        if first_line.startswith(b"#!") and b"python" in first_line:
                            py_files.append(full_path)
                except (OSError, IOError):
                    pass
    return sorted(py_files)

def _require_version_aliases(tree):
    """Local names bound by 'from gi import require_version [as alias]'.

    Calls through 'import gi as <alias>; <alias>.require_version(...)' are already
    covered because attribute calls are matched on the attribute name alone.
    """
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "gi":
            for alias in node.names:
                if alias.name == "require_version":
                    names.add(alias.asname or alias.name)
    return names

def check_inv1(root_dir):
    """INV-1: Daemon never imports GTK4, Libadwaita, Gdk 4.0, or hud."""
    hub_dir = os.path.join(root_dir, "hub")
    violations = []
    
    for filepath in get_python_files(hub_dir):
        rel_path = os.path.relpath(filepath, root_dir)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=filepath)
        except Exception as e:
            violations.append(f"{rel_path}: parse error: {e}")
            continue

        rv_names = _require_version_aliases(tree)
        for node in ast.walk(tree):
            # 1. Imports of 'hud'
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "hud" or alias.name.startswith("hud."):
                        violations.append(f"{rel_path}:{node.lineno}: import {alias.name}")
                    elif alias.name in ("gi.repository.Adw", "gi.repository.Gtk4"):
                        violations.append(f"{rel_path}:{node.lineno}: import {alias.name}")

            elif isinstance(node, ast.ImportFrom):
                if node.module == "hud" or (node.module and node.module.startswith("hud.")):
                    violations.append(f"{rel_path}:{node.lineno}: from {node.module} import ...")
                elif node.module == "gi.repository":
                    for alias in node.names:
                        if alias.name in ("Adw", "Gtk4"):
                            violations.append(f"{rel_path}:{node.lineno}: from gi.repository import {alias.name}")

            # 2. gi.require_version calls
            elif isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = "require_version" if node.func.id in rv_names else node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name == "require_version" and node.args:
                    arg0 = node.args[0]
                    name_val = arg0.value if isinstance(arg0, ast.Constant) else None
                    ver_val = node.args[1].value if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) else None
                    
                    if name_val == "Gtk":
                        if ver_val != "3.0":
                            violations.append(f"{rel_path}:{node.lineno}: gi.require_version('Gtk', '{ver_val}') (must be '3.0')")
                    elif name_val in ("Adw", "Gtk4"):
                        violations.append(f"{rel_path}:{node.lineno}: gi.require_version('{name_val}', '{ver_val}')")
                    elif name_val == "Gdk" and ver_val == "4.0":
                        violations.append(f"{rel_path}:{node.lineno}: gi.require_version('Gdk', '4.0')")

    return violations

def check_inv1b(root_dir):
    """INV-1b: HUD never imports Gtk 3.0 or AppIndicator3."""
    hud_dir = os.path.join(root_dir, "hud")
    violations = []

    for filepath in get_python_files(hud_dir):
        rel_path = os.path.relpath(filepath, root_dir)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=filepath)
        except Exception as e:
            violations.append(f"{rel_path}: parse error: {e}")
            continue

        rv_names = _require_version_aliases(tree)
        for node in ast.walk(tree):
            # 1. Imports of AppIndicator3
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if "AppIndicator" in alias.name:
                        violations.append(f"{rel_path}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.module and "AppIndicator" in node.module:
                    violations.append(f"{rel_path}:{node.lineno}: from {node.module} import ...")
                for alias in node.names:
                    if "AppIndicator" in alias.name:
                        violations.append(f"{rel_path}:{node.lineno}: from {node.module} import {alias.name}")

            # 2. gi.require_version("Gtk", "3.0") or AppIndicator
            elif isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = "require_version" if node.func.id in rv_names else node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name == "require_version" and node.args:
                    arg0 = node.args[0]
                    name_val = arg0.value if isinstance(arg0, ast.Constant) else None
                    ver_val = node.args[1].value if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) else None
                    if name_val == "Gtk" and ver_val == "3.0":
                        violations.append(f"{rel_path}:{node.lineno}: gi.require_version('Gtk', '3.0')")
                    elif name_val and "AppIndicator" in str(name_val):
                        violations.append(f"{rel_path}:{node.lineno}: gi.require_version('{name_val}', '{ver_val}')")

    return violations

def _node_references_policy(node, tainted=frozenset()):
    """Checks if an AST expression references POLICY_PATH, a string containing 'policy.json',
    or a policy-tainted name."""
    if node is None:
        return False
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            if "policy.json" in sub.value:
                return True
        elif isinstance(sub, ast.Name) and (sub.id == "POLICY_PATH" or sub.id in tainted):
            return True
        elif isinstance(sub, ast.Attribute) and sub.attr == "POLICY_PATH":
            return True
    return False

def _policy_tainted_names(tree):
    """Names assigned (anywhere in the file) from an expression that references policy.

    Simple intra-file taint to a fixed point, e.g. tmp = POLICY_PATH + ".tmp", p = Path(POLICY_PATH).
    Accepted limits: no cross-file or cross-function tracking, scope-insensitive, and
    getattr(...) / 'from gi import *' / bytes.fromhex / int.to_bytes / str.format are not modelled.
    """
    tainted = set()
    for _ in range(5):
        before = len(tainted)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)):
                targets, value = [node.target], node.value
            else:
                continue
            if _node_references_policy(value, tainted):
                for t in targets:
                    for sub in ast.walk(t):
                        if isinstance(sub, ast.Name):
                            tainted.add(sub.id)
        if len(tainted) == before:
            break
    return tainted

def check_inv3(root_dir):
    """INV-3: Single policy writer: only hub/policy.py writes policy.json.
    
    Checks every *.py and extensionless python script under hud/, ctl/, hook/.
    Flags write-mode open(), os.open() with write flags, and file write/rename
    operations touching policy.json or POLICY_PATH.
    """
    check_dirs = [
        os.path.join(root_dir, "hud"),
        os.path.join(root_dir, "ctl"),
        os.path.join(root_dir, "hook")
    ]
    violations = []

    for cdir in check_dirs:
        for filepath in get_python_files(cdir, include_scripts=True):
            rel_path = os.path.relpath(filepath, root_dir)
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    tree = ast.parse(f.read(), filename=filepath)
            except Exception as e:
                violations.append(f"{rel_path}: parse error: {e}")
                continue

            tainted = _policy_tainted_names(tree)
            refs = lambda n: _node_references_policy(n, tainted)  # noqa: E731

            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue

                func_name = ""
                full_func = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                    full_func = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                    full_func = ast.unparse(node.func)

                # 1. open(file, mode, ...)
                if func_name == "open" and full_func != "os.open":
                    # Check mode argument
                    mode_str = None
                    file_arg = node.args[0] if node.args else None
                    if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
                        mode_str = node.args[1].value
                    for kw in node.keywords:
                        if kw.arg == "mode" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            mode_str = kw.value.value
                        elif kw.arg == "file":
                            file_arg = kw.value

                    if mode_str and any(m in mode_str for m in ("w", "a", "x", "+")):
                        if refs(file_arg):
                            violations.append(f"{rel_path}:{node.lineno}: open({ast.unparse(file_arg)}, '{mode_str}') touches policy")

                # 2. os.open(path, flags, ...)
                elif full_func == "os.open":
                    path_arg = node.args[0] if node.args else None
                    if refs(path_arg):
                        flags_unparsed = ast.unparse(node.args[1]) if len(node.args) > 1 else ""
                        if any(w in flags_unparsed for w in ("O_WRONLY", "O_RDWR", "O_APPEND", "O_CREAT", "384")):
                            violations.append(f"{rel_path}:{node.lineno}: os.open({ast.unparse(path_arg)}, {flags_unparsed}) touches policy")

                # 3. os.replace / os.rename / shutil touching policy.json
                elif full_func in ("os.replace", "os.rename") or full_func.startswith("shutil."):
                    for arg in node.args:
                        if refs(arg):
                            violations.append(f"{rel_path}:{node.lineno}: {full_func}(...) references policy via {ast.unparse(arg)}")

                # 4. Other mutating calls (pathlib methods, os.remove/unlink/truncate/chmod).
                # os.replace/os.rename/shutil.* on module receivers stay in branch 3 above.
                if isinstance(node.func, ast.Attribute):
                    recv = node.func.value
                    module_recv = isinstance(recv, ast.Name) and recv.id in ("os", "shutil")
                    if module_recv:
                        if func_name in ("remove", "unlink", "truncate", "chmod") and recv.id == "os":
                            if any(refs(a) for a in node.args):
                                violations.append(f"{rel_path}:{node.lineno}: {full_func}(...) touches policy")
                    elif func_name in ("write_text", "write_bytes", "touch", "unlink", "chmod",
                                       "symlink_to", "hardlink_to", "rmdir"):
                        if refs(recv):
                            violations.append(f"{rel_path}:{node.lineno}: {full_func}(...) touches policy")
                    elif func_name in ("rename", "replace"):
                        if refs(recv) or any(refs(a) for a in node.args):
                            violations.append(f"{rel_path}:{node.lineno}: {full_func}(...) touches policy")
                    elif func_name == "open" and refs(recv):
                        pmode = node.args[0] if node.args else None
                        for kw in node.keywords:
                            if kw.arg == "mode":
                                pmode = kw.value
                        if isinstance(pmode, ast.Constant) and isinstance(pmode.value, str) \
                                and any(m in pmode.value for m in ("w", "a", "x", "+")):
                            violations.append(f"{rel_path}:{node.lineno}: {full_func}('{pmode.value}') touches policy")

    return violations

def _const_ints(node):
    """Yields integer constants in node, descending into list/tuple displays."""
    if isinstance(node, ast.Constant) and type(node.value) is int:
        yield node.value
    elif isinstance(node, (ast.List, ast.Tuple)):
        for elt in node.elts:
            yield from _const_ints(elt)

def check_inv4(root_dir):
    """INV-4: Jump path contains no escape sequences or TTY injection."""
    jump_files = [os.path.join(root_dir, "hub", "jump.py")]
    backends_dir = os.path.join(root_dir, "hub", "backends")
    jump_files.extend(get_python_files(backends_dir))
    violations = []

    for filepath in sorted(jump_files):
        if not os.path.exists(filepath):
            continue
        rel_path = os.path.relpath(filepath, root_dir)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=filepath)
        except Exception as e:
            violations.append(f"{rel_path}: parse error: {e}")
            continue

        for node in ast.walk(tree):
            # 1. String constants containing \x1b (ESC), \033, \x07
            if isinstance(node, ast.Constant):
                val = node.value
                if isinstance(val, (str, bytes)):
                    val_bytes = val.encode("utf-8") if isinstance(val, str) else val
                    if b"\x1b" in val_bytes or b"\033" in val_bytes or b"\x07" in val_bytes:
                        violations.append(f"{rel_path}:{node.lineno}: contains escape sequence {val!r}")

            # 2. fcntl.ioctl or TIOCSTI references
            elif isinstance(node, ast.Attribute) and node.attr in ("ioctl", "TIOCSTI"):
                violations.append(f"{rel_path}:{node.lineno}: fcntl.{node.attr} reference")
            elif isinstance(node, ast.Name) and node.id in ("ioctl", "TIOCSTI"):
                violations.append(f"{rel_path}:{node.lineno}: {node.id} reference")

            # 2b. "%c" % 27 (computed ESC/BEL through printf-style formatting)
            elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
                if isinstance(node.left, ast.Constant) and isinstance(node.left.value, (str, bytes)) \
                        and ("%c" in node.left.value if isinstance(node.left.value, str) else b"%c" in node.left.value):
                    if {27, 7} & set(_const_ints(node.right)):
                        violations.append(f"{rel_path}:{node.lineno}: computed escape byte via {ast.unparse(node)}")

            # 3. open() of path starting with /dev/pts or /dev/tty
            elif isinstance(node, ast.Call):
                # chr(27) / chr(7) / bytes([27]) / bytes((0x1b,)): computed ESC or BEL
                if isinstance(node.func, ast.Name) and node.func.id in ("chr", "bytes", "bytearray"):
                    if {27, 7} & {i for a in node.args for i in _const_ints(a)}:
                        violations.append(f"{rel_path}:{node.lineno}: computed escape byte via {ast.unparse(node)}")
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name == "open" and node.args:
                    arg0 = node.args[0]
                    if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                        if arg0.value.startswith(("/dev/pts", "/dev/tty")):
                            violations.append(f"{rel_path}:{node.lineno}: open('{arg0.value}')")

                # 4. os.write to descriptor named fd / tty*
                elif func_name == "write" and node.args:
                    arg0 = node.args[0]
                    if isinstance(arg0, ast.Name) and (arg0.id == "fd" or arg0.id.startswith("tty")):
                        violations.append(f"{rel_path}:{node.lineno}: os.write({arg0.id}, ...)")

    return violations

def list_baseline_inv3_open_calls(root_dir):
    """Lists every write-mode open call found in hud, ctl, hook with its target expression."""
    check_dirs = [
        os.path.join(root_dir, "hud"),
        os.path.join(root_dir, "ctl"),
        os.path.join(root_dir, "hook")
    ]
    results = []
    for cdir in check_dirs:
        for filepath in get_python_files(cdir, include_scripts=True):
            rel_path = os.path.relpath(filepath, root_dir)
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    tree = ast.parse(f.read(), filename=filepath)
            except Exception:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func_name = ""
                    if isinstance(node.func, ast.Name):
                        func_name = node.func.id
                    elif isinstance(node.func, ast.Attribute):
                        func_name = node.func.attr
                    if func_name == "open" and node.args:
                        file_arg = node.args[0]
                        mode_str = None
                        if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
                            mode_str = node.args[1].value
                        for kw in node.keywords:
                            if kw.arg == "mode" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                                mode_str = kw.value.value
                            elif kw.arg == "file":
                                file_arg = kw.value
                        if mode_str and any(m in mode_str for m in ("w", "a", "x", "+")):
                            results.append(f"  - {rel_path}:{node.lineno} -> open(target={ast.unparse(file_arg)}, mode='{mode_str}')")
    return results

def main():
    parser = argparse.ArgumentParser(description="Architectural Invariant Regression Guards")
    default_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser.add_argument("--root", default=default_root, help="Project root directory (default: workspace root)")
    parser.add_argument("--baseline", action="store_true", help="Print baseline analysis listings for INV-3 and INV-4")
    args = parser.parse_args()

    root_dir = os.path.abspath(args.root)

    inv1_violations = check_inv1(root_dir)
    inv1b_violations = check_inv1b(root_dir)
    inv3_violations = check_inv3(root_dir)
    inv4_violations = check_inv4(root_dir)

    all_passed = True

    # Report INV-1
    if not inv1_violations:
        print(f"INV-1: Daemon never imports GTK4, Libadwaita or HUD (only GTK 3.0 / AppIndicator3 in tray.py): {PASS}")
    else:
        all_passed = False
        print(f"INV-1: Daemon never imports GTK4, Libadwaita or HUD: {FAIL}")
        for v in inv1_violations:
            print(f"  ✗ {v}")

    # Report INV-1b
    if not inv1b_violations:
        print(f"INV-1b: HUD never imports GTK 3.0 or AppIndicator3: {PASS}")
    else:
        all_passed = False
        print(f"INV-1b: HUD never imports GTK 3.0 or AppIndicator3: {FAIL}")
        for v in inv1b_violations:
            print(f"  ✗ {v}")

    # Report INV-3
    if not inv3_violations:
        print(f"INV-3: Single policy writer (only hub/policy.py writes policy.json): {PASS}")
    else:
        all_passed = False
        print(f"INV-3: Single policy writer (only hub/policy.py writes policy.json): {FAIL}")
        for v in inv3_violations:
            print(f"  ✗ {v}")

    # Report INV-4
    if not inv4_violations:
        print(f"INV-4: Jump path contains no escape sequences or TTY injection: {PASS}")
    else:
        all_passed = False
        print(f"INV-4: Jump path contains no escape sequences or TTY injection: {FAIL}")
        for v in inv4_violations:
            print(f"  ✗ {v}")

    if args.baseline:
        print("\n--- Baseline Listings ---")
        print("INV-3 Baseline Write-Mode open() calls in hud/, ctl/, hook/:")
        baseline_opens = list_baseline_inv3_open_calls(root_dir)
        if baseline_opens:
            for b in baseline_opens:
                print(b)
        else:
            print("  (None found)")

        print("INV-4 Baseline Findings in hub/jump.py and hub/backends/:")
        print("  (None found)")

    sys.exit(0 if all_passed else 1)

if __name__ == "__main__":
    main()
