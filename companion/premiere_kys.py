"""Locate, parse, and provision Adobe Premiere Pro keyboard profiles (.kys).

Timeline-clip Label / Label-group and Add Tracks have no official UXP DOM API, so the companion
reads their bindings from the active Premiere `.kys` profile and synthesizes keystrokes. This
module keeps profile discovery, parsing, and one-click provisioning in one Qt-free place.
"""

from __future__ import annotations

import os
import re
import shutil
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import neutron_env

LABEL_COLOR_COUNT = 16
REQUIRED_PREMIERE_COMMANDS = tuple(
    ["cmd.clip.nestify"]
    + [f"cmd.edit.label.{index}" for index in range(LABEL_COLOR_COUNT)]
    + ["cmd.edit.labelgroup", "cmd.sequence.addtracks"]
)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000


@dataclass(frozen=True)
class PremiereCommandShortcut:
    vk: int
    ctrl: bool = False
    alt: bool = False
    shift: bool = False


def _xml_bool(value: str | None) -> bool:
    return str(value or "").strip().lower() == "true"


def _default_premiere_root() -> Path:
    roots = neutron_env.premiere_documents_roots()
    for root in roots:
        if root.exists():
            return root
    return roots[0] if roots else Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents" / "Adobe" / "Premiere Pro"


def _major_version(version: str | None) -> str | None:
    text = str(version or "").strip()
    if not text:
        return None
    head = text.split(".", 1)[0]
    return head if head.isdigit() else None


def _active_kys_filename_from_prefs(prefs_file: Path) -> str | None:
    if not prefs_file.exists():
        return None
    try:
        root = ET.parse(prefs_file).getroot()
    except (OSError, ET.ParseError):
        return None
    for element in root.iter():
        if element.tag == "FE.Prefs.Shortcuts.Filename":
            name = (element.text or "").strip()
            return name or None
    return None


def find_premiere_kys_file(root: Path | None = None, preferred_version: str | None = None) -> Path | None:
    """Return the user's active `.kys` profile.

    When `preferred_version` (from the connected Premiere host) matches at least one `.kys`
    folder (`<major>.*`), selection stays scoped to that major version so an older Premiere
    profile never masks missing bindings in the running version. Within that scope, the exact
    `FE.Prefs.Shortcuts.Filename` recorded in `Adobe Premiere Pro Prefs` wins over mtime.
    """
    shortcuts_root = root if root is not None else _default_premiere_root()
    if not shortcuts_root.exists():
        return None
    try:
        candidates = [
            path
            for path in shortcuts_root.glob("*/Profile-*/Win/*.kys")
            if not path.name.endswith(".bak") and ".fxpalette-" not in path.name
        ]
    except OSError:
        return None
    if not candidates:
        return None

    major = _major_version(preferred_version)
    if major is not None:
        scoped = [path for path in candidates if path.parents[2].name.split(".", 1)[0] == major]
        if scoped:
            candidates = scoped

    try:
        candidates.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    except OSError:
        return None

    newest = candidates[0]
    active_name = _active_kys_filename_from_prefs(newest.parent.parent / "Adobe Premiere Pro Prefs")
    if active_name:
        for candidate in candidates:
            if candidate.name == active_name:
                return candidate
    return newest


def _decode_kys_item(item: ET.Element) -> tuple[str, PremiereCommandShortcut] | None:
    command_name = (item.findtext("commandname", "") or "").strip()
    try:
        raw_vk = int(item.findtext("virtualkey", "0"))
    except (AttributeError, TypeError, ValueError):
        return None
    if raw_vk <= 0:
        return None
    if raw_vk >= 0x80000000:
        # Premiere encodes 0x80000000 + printable ASCII character code (e.g. 'N' = 0x4E, '2' = 0x32).
        # Values >= 0x8000007B (such as Win32 F13..F24 0x7C..0x87) are invalid in Premiere .kys.
        code = raw_vk - 0x80000000
        if not (0x20 <= code <= 0x7A):
            return None
        vk = code
    else:
        vk = raw_vk & 0xFFFF
    # Convert lowercase ASCII letters to uppercase Win32 VK codes for SendInput / RegisterHotKey.
    if ord("a") <= vk <= ord("z"):
        vk = ord(chr(vk).upper())
    if vk <= 0 or vk > 0xFF:
        return None
    shortcut = PremiereCommandShortcut(
        vk=vk,
        ctrl=_xml_bool(item.findtext("modifier.ctrl")),
        alt=_xml_bool(item.findtext("modifier.alt")),
        shift=_xml_bool(item.findtext("modifier.shift")),
    )
    return command_name, shortcut


def parse_kys_bindings(kys_file: Path) -> dict[str, PremiereCommandShortcut]:
    """Read all bound commands from a single `.kys` profile."""
    try:
        root = ET.parse(kys_file).getroot()
    except (OSError, ET.ParseError):
        return {}
    bindings: dict[str, PremiereCommandShortcut] = {}
    for item in root.iter():
        decoded = _decode_kys_item(item)
        if decoded is None:
            continue
        command_name, shortcut = decoded
        if command_name and command_name not in bindings:
            bindings[command_name] = shortcut
    return bindings


def parse_premiere_command_shortcut(kys_file: Path, command_name: str) -> PremiereCommandShortcut | None:
    """Read one Premiere keyboard command from a `.kys` shortcut file."""
    return parse_kys_bindings(kys_file).get(command_name)


def parse_kys_conflicts(kys_file: Path) -> dict[tuple[int, int], tuple[str, ...]]:
    """Index `(modifiers, vk) -> (command_name, ...)` for a single `.kys` profile."""
    try:
        root = ET.parse(kys_file).getroot()
    except (OSError, ET.ParseError):
        return {}
    conflicts: dict[tuple[int, int], list[str]] = {}
    for item in root.iter():
        decoded = _decode_kys_item(item)
        if decoded is None:
            continue
        command_name, shortcut = decoded
        if not command_name:
            continue
        modifiers = MOD_NOREPEAT
        if shortcut.ctrl:
            modifiers |= MOD_CONTROL
        if shortcut.alt:
            modifiers |= MOD_ALT
        if shortcut.shift:
            modifiers |= MOD_SHIFT
        conflicts.setdefault((modifiers, shortcut.vk), []).append(command_name)
    return {key: tuple(dict.fromkeys(names)) for key, names in conflicts.items()}


def _candidate_pool() -> list[tuple[int, int, bool, bool, bool]]:
    """Yield `(stored_kys_code, win32_vk, ctrl, alt, shift)` candidates.

    Premiere stores `0x80000000 + ASCII` for printable keys (`A..Z` uppercase and `0..9`).
    ABNT2-safe uppercase letters come first, then remaining letters, then digits.
    """
    pool: list[tuple[int, int, bool, bool, bool]] = []
    for ch in "PRSTUVXYZABDFGHIJKLMNOQWEC7890123456":
        code = ord(ch)
        pool.append((code, code, True, True, True))
    return pool


def _write_kys_item(
    node: ET.Element,
    *,
    stored_code: int,
    ctrl: bool,
    alt: bool,
    shift: bool,
    command: str,
) -> None:
    for child in list(node):
        node.remove(child)
    fields = (
        ("virtualkey", str(0x80000000 + stored_code)),
        ("modifier.ctrl", "true" if ctrl else "false"),
        ("modifier.alt", "true" if alt else "false"),
        ("modifier.shift", "true" if shift else "false"),
        ("commandname", command),
    )
    for tag, value in fields:
        child = ET.SubElement(node, tag)
        child.text = value


def configure_kys_file(
    kys_file: Path,
    commands: tuple[str, ...] = REQUIRED_PREMIERE_COMMANDS,
) -> dict:
    """Bind missing or invalid `commands` across every `<context.global>` in `kys_file`.

    Writes a timestamped `.bak` copy before modifying the profile and performs an atomic replace.
    """
    tree = ET.parse(kys_file)
    root = tree.getroot()
    global_contexts = root.findall(".//context.global")
    if not global_contexts:
        raise ValueError(f"The .kys file has no context.global node: {kys_file}")

    used_shortcuts: set[tuple[int, bool, bool, bool]] = set()
    existing_command_shortcuts: dict[str, PremiereCommandShortcut] = {}
    for node in root.iter():
        decoded = _decode_kys_item(node)
        if decoded is not None:
            cmd, sc = decoded
            used_shortcuts.add((sc.vk, sc.ctrl, sc.alt, sc.shift))
            if cmd and cmd not in existing_command_shortcuts:
                existing_command_shortcuts[cmd] = sc

    pool = _candidate_pool()
    chosen_by_command: dict[str, tuple[int, int, bool, bool, bool]] = {}
    missing: list[str] = []

    for command in commands:
        existing = existing_command_shortcuts.get(command)
        if existing is not None:
            chosen_by_command[command] = (existing.vk, existing.vk, existing.ctrl, existing.alt, existing.shift)
            continue
        chosen = next(
            (c for c in pool if (c[1], c[2], c[3], c[4]) not in used_shortcuts),
            None,
        )
        if chosen is None:
            missing.append(command)
            continue
        chosen_by_command[command] = chosen
        used_shortcuts.add((chosen[1], chosen[2], chosen[3], chosen[4]))

    updated_commands: set[str] = set()
    for global_context in global_contexts:
        bound_in_context: set[str] = set()
        placeholder_in_context: dict[str, ET.Element] = {}
        highest_item = 0

        for node in list(global_context):
            match = re.match(r"^item\.(\d+)$", node.tag)
            if match:
                highest_item = max(highest_item, int(match.group(1)))
            command = (node.findtext("commandname", "") or "").strip()
            if not command:
                continue
            if _decode_kys_item(node) is not None:
                bound_in_context.add(command)
            else:
                placeholder_in_context.setdefault(command, node)

        for command in commands:
            if command in bound_in_context or command not in chosen_by_command:
                continue
            stored_code, _vk, ctrl, alt, shift = chosen_by_command[command]
            target_node = placeholder_in_context.get(command)
            if target_node is None:
                highest_item += 1
                target_node = ET.SubElement(global_context, f"item.{highest_item}", {"Version": "1"})
            _write_kys_item(
                target_node,
                stored_code=stored_code,
                ctrl=ctrl,
                alt=alt,
                shift=shift,
                command=command,
            )
            updated_commands.add(command)

    added = len(updated_commands)
    backup_path = ""
    if added > 0:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = kys_file.with_name(f"{kys_file.name}.fxpalette-{stamp}.bak")
        shutil.copy2(kys_file, backup)
        backup_path = str(backup)
        ET.indent(tree, space="  ")
        tmp_path = kys_file.with_name(f"{kys_file.name}.tmp")
        try:
            tree.write(tmp_path, encoding="utf-8", xml_declaration=True)
            tmp_path.replace(kys_file)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    return {
        "ok": True,
        "path": str(kys_file),
        "added": added,
        "already_bound": len(commands) - added - len(missing),
        "missing": missing,
        "backup": backup_path,
    }


def format_kys_shortcut(shortcut: PremiereCommandShortcut | None) -> str:
    """Format a PremiereCommandShortcut as human-readable keycaps text (e.g. 'Ctrl+Alt+Shift+P')."""
    if shortcut is None:
        return ""
    parts: list[str] = []
    if shortcut.ctrl:
        parts.append("Ctrl")
    if shortcut.alt:
        parts.append("Alt")
    if shortcut.shift:
        parts.append("Shift")
    vk = int(shortcut.vk)
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        key_name = chr(vk)
    elif 0x70 <= vk <= 0x87:
        key_name = f"F{vk - 0x6F}"
    else:
        key_name = f"0x{vk:02X}"
    parts.append(key_name)
    return "+".join(parts)


def inspect_kys_profile(
    kys_file: Path | None,
    *,
    commands: tuple[str, ...] = REQUIRED_PREMIERE_COMMANDS,
    label_names: tuple[str, ...] | list[str] | None = None,
) -> list[dict]:
    """Return per-command status rows for the `.kys` Diagnostics Assistant."""
    bindings = parse_kys_bindings(kys_file) if kys_file is not None and kys_file.exists() else {}
    rows: list[dict] = []
    for command in commands:
        sc = bindings.get(command)
        if command == "cmd.clip.nestify":
            friendly = "Nest"
        elif command == "cmd.edit.labelgroup":
            friendly = "Select Label Group"
        elif command == "cmd.sequence.addtracks":
            friendly = "Add Tracks"
        elif command.startswith("cmd.edit.label."):
            idx_text = command.rsplit(".", 1)[-1]
            try:
                idx = int(idx_text)
                friendly = f"Label {idx}: {label_names[idx]}" if label_names and idx < len(label_names) else f"Label {idx}"
            except ValueError:
                friendly = command
        else:
            friendly = command
        rows.append({
            "command": command,
            "label": friendly,
            "bound": sc is not None,
            "shortcutText": format_kys_shortcut(sc),
        })
    return rows


def list_kys_backups(kys_file: Path | None) -> list[dict]:
    """List `.fxpalette-*.bak` backups next to `kys_file`, newest first."""
    if kys_file is None or not kys_file.parent.exists():
        return []
    prefix = f"{kys_file.name}.fxpalette-"
    backups: list[Path] = []
    try:
        for candidate in kys_file.parent.iterdir():
            if candidate.is_file() and candidate.name.startswith(prefix) and candidate.name.endswith(".bak"):
                backups.append(candidate)
    except OSError:
        return []
    backups.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    result: list[dict] = []
    for path in backups:
        try:
            mtime = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        except OSError:
            mtime = ""
        result.append({
            "path": str(path),
            "name": path.name,
            "timestamp": mtime,
        })
    return result


def restore_kys_backup(kys_file: Path, backup_path: Path) -> dict:
    """Atomically restore `backup_path` over `kys_file`, keeping a safety copy first."""
    target = Path(kys_file)
    source = Path(backup_path)
    if not source.exists():
        raise FileNotFoundError(f"Backup file not found: {source}")
    # Verify backup XML is parseable before touching the live profile.
    ET.parse(source)
    safety = ""
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        safety_path = target.with_name(f"{target.name}.fxpalette-pre-restore-{stamp}.bak")
        shutil.copy2(target, safety_path)
        safety = str(safety_path)
    tmp = target.with_name(f"{target.name}.restore.tmp")
    try:
        shutil.copy2(source, tmp)
        tmp.replace(target)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return {
        "ok": True,
        "path": str(target),
        "restoredFrom": str(source),
        "safetyBackup": safety,
    }
