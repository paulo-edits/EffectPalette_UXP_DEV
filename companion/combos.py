"""Combo (Action Stack) data model and validation for FX.palette.

A Combo chains multiple heterogeneous palette actions (effects, presets, generic
items, labels, timeline actions) under one searchable name and optional shortcut.
Pure Python, Qt-free.
"""

from __future__ import annotations

import uuid
from typing import Mapping, Sequence


def normalize_combo_name(name: str) -> str:
    return " ".join(str(name or "").strip().lower().split())


def sanitize_combo_step(raw: object) -> dict | None:
    if not isinstance(raw, Mapping):
        return None
    step_type = str(raw.get("type") or "").strip()
    name = str(raw.get("name") or "").strip()
    # Prevent recursive combos and ephemeral rows inside a combo.
    if not step_type or not name or step_type in {"combo", "slash_command"}:
        return None
    cleaned: dict = {"type": step_type, "name": name}
    for optional_key in (
        "category",
        "action",
        "scope",
        "effectName",
        "param",
        "value",
        "genericKey",
        "matchName",
        "transitionPlacement",
        "labelIndex",
        "labelColor",
        "mediaPath",
        "favoriteType",
        "treePath",
        "nestName",
        "nestBin",
        "query",
    ):
        if optional_key in raw and raw[optional_key] is not None:
            cleaned[optional_key] = raw[optional_key]
    return cleaned


def sanitize_combo_entry(raw: object) -> dict | None:
    if not isinstance(raw, Mapping):
        return None
    name = str(raw.get("name") or "").strip()
    if not name:
        return None
    raw_steps = raw.get("steps")
    if not isinstance(raw_steps, Sequence) or isinstance(raw_steps, (str, bytes)):
        return None
    steps = [step for step in (sanitize_combo_step(s) for s in raw_steps) if step is not None]
    if not steps:
        return None
    combo_id = str(raw.get("id") or "").strip() or f"combo-{uuid.uuid4().hex[:8]}"
    return {
        "id": combo_id,
        "name": name,
        "steps": steps,
    }


def sanitize_combo_entries(raw: object) -> list[dict]:
    if not isinstance(raw, (list, tuple)):
        return []
    seen_names: set[str] = set()
    cleaned: list[dict] = []
    for entry in raw:
        item = sanitize_combo_entry(entry)
        if item is None:
            continue
        norm = normalize_combo_name(item["name"])
        if norm in seen_names:
            continue
        seen_names.add(norm)
        cleaned.append(item)
    return cleaned


def combo_to_catalog_item(entry: Mapping) -> dict:
    steps = entry.get("steps") or []
    step_names = [str(s.get("name") or "") for s in steps if isinstance(s, Mapping)]
    summary = " -> ".join(step_names[:3]) + (f" (+{len(step_names) - 3})" if len(step_names) > 3 else "")
    return {
        "type": "combo",
        "id": str(entry.get("id") or ""),
        "name": str(entry.get("name") or ""),
        "category": summary or "Combo",
        "steps": [dict(s) for s in steps if isinstance(s, Mapping)],
        "searchText": " ".join([str(entry.get("name") or ""), "combo", "stack", *step_names]),
    }
