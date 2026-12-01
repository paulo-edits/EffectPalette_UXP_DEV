"""Frecency ranking and pinned items for FX.palette.

Pure Python, Qt-free, and file-I/O-free so both the search engine and unit tests
can evaluate usage decay, pinning, and the palette's idle state deterministically.
"""

from __future__ import annotations

import time
from typing import Iterable, Mapping, Sequence

IDLE_MAX_ITEMS = 6
MAX_USAGE_ENTRIES = 200
FRECENCY_HALF_LIFE_DAYS = 14.0
FRECENCY_MAX_BONUS = 45.0

# Synthetic/ephemeral palette rows that should never be pinned or tracked for usage.
_NON_TRACKABLE_TYPES = frozenset({"slash_command"})


def item_key(payload: Mapping | None) -> str:
    """Return a stable string identity for a palette item payload, or '' if untrackable."""
    if not isinstance(payload, Mapping):
        return ""
    item_type = str(payload.get("type") or "").strip()
    name = str(payload.get("name") or "").strip()
    if not item_type or not name or item_type in _NON_TRACKABLE_TYPES:
        return ""
    if item_type == "preset":
        category = str(payload.get("category") or "").strip()
        return f"preset:{category}:{name}"
    if item_type == "timeline_action":
        action = str(payload.get("action") or "").strip()
        return f"timeline_action:{action}:{name}"
    if item_type == "label_color":
        idx = payload.get("labelIndex")
        return f"label_color:{idx}" if idx is not None else f"label_color:{name}"
    return f"{item_type}:{name}"


def frecency_score(count: int | float, last_used_ts: float, now_ts: float | None = None) -> float:
    """Exponential time-decayed frequency score (14-day half-life)."""
    if count <= 0:
        return 0.0
    now = time.time() if now_ts is None else float(now_ts)
    age_days = max(0.0, (now - float(last_used_ts)) / 86400.0)
    return float(count) * (0.5 ** (age_days / FRECENCY_HALF_LIFE_DAYS))


def frecency_bonus(key: str, usage: Mapping[str, Mapping] | None, now_ts: float | None = None) -> float:
    """Return a bounded [0, FRECENCY_MAX_BONUS) tie-breaker bonus for search ranking."""
    if not key or not isinstance(usage, Mapping):
        return 0.0
    entry = usage.get(key)
    if not isinstance(entry, Mapping):
        return 0.0
    try:
        count = int(entry.get("count", 0))
        last_used = float(entry.get("lastUsed", 0.0))
    except (TypeError, ValueError):
        return 0.0
    score = frecency_score(count, last_used, now_ts=now_ts)
    if score <= 0.0:
        return 0.0
    return FRECENCY_MAX_BONUS * (score / (score + 5.0))


def sanitize_usage_map(raw: object) -> dict[str, dict]:
    if not isinstance(raw, Mapping):
        return {}
    cleaned: dict[str, dict] = {}
    for key, entry in raw.items():
        if not isinstance(key, str) or not key.strip() or not isinstance(entry, Mapping):
            continue
        try:
            count = int(entry.get("count", 0))
            last_used = float(entry.get("lastUsed", 0.0))
        except (TypeError, ValueError):
            continue
        if count > 0 and last_used >= 0.0:
            cleaned[key] = {"count": count, "lastUsed": last_used}
    return cleaned


def sanitize_pins_list(raw: object) -> list[str]:
    if not isinstance(raw, (list, tuple)):
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for entry in raw:
        key = str(entry or "").strip()
        if key and key not in seen:
            seen.add(key)
            cleaned.append(key)
    return cleaned


def record_usage_in_dict(
    usage: Mapping[str, Mapping] | None,
    payload: Mapping | None,
    now_ts: float | None = None,
) -> dict[str, dict]:
    """Return a new usage dict with `payload` incremented and pruned to MAX_USAGE_ENTRIES."""
    result = sanitize_usage_map(usage)
    key = item_key(payload)
    if not key:
        return result
    now = time.time() if now_ts is None else float(now_ts)
    prev = result.get(key)
    prev_count = int(prev["count"]) if prev else 0
    result[key] = {"count": prev_count + 1, "lastUsed": now}
    if len(result) > MAX_USAGE_ENTRIES:
        ranked = sorted(
            result.items(),
            key=lambda kv: frecency_score(kv[1]["count"], kv[1]["lastUsed"], now_ts=now),
            reverse=True,
        )
        result = dict(ranked[:MAX_USAGE_ENTRIES])
    return result


def toggle_pin_in_list(pins: Sequence[str] | None, payload: Mapping | None) -> tuple[list[str], bool]:
    """Toggle `payload` in `pins`. Returns `(updated_pins, is_now_pinned)`."""
    cleaned = sanitize_pins_list(pins)
    key = item_key(payload)
    if not key:
        return cleaned, False
    if key in cleaned:
        return [entry for entry in cleaned if entry != key], False
    return cleaned + [key], True


def build_idle_items(
    catalog_items: Iterable[Mapping],
    *,
    pins: Sequence[str] | None,
    usage: Mapping[str, Mapping] | None,
    type_filters: set[str] | None = None,
    limit: int = IDLE_MAX_ITEMS,
    now_ts: float | None = None,
) -> list[dict]:
    """Build the palette's idle list: pinned items first, then top frequent items up to `limit`."""
    by_key: dict[str, dict] = {}
    for item in catalog_items:
        if not isinstance(item, Mapping):
            continue
        if type_filters is not None and item.get("type") not in type_filters:
            continue
        key = item_key(item)
        if key and key not in by_key:
            by_key[key] = dict(item)

    result: list[dict] = []
    used_keys: set[str] = set()

    for key in sanitize_pins_list(pins):
        item = by_key.get(key)
        if item is None:
            continue
        copy = dict(item)
        copy["_idleKind"] = "pinned"
        result.append(copy)
        used_keys.add(key)

    remaining = max(0, int(limit) - len(result))
    if remaining > 0 and isinstance(usage, Mapping):
        now = time.time() if now_ts is None else float(now_ts)
        scored: list[tuple[float, str, dict]] = []
        for key, entry in sanitize_usage_map(usage).items():
            if key in used_keys:
                continue
            item = by_key.get(key)
            if item is None:
                continue
            score = frecency_score(entry["count"], entry["lastUsed"], now_ts=now)
            if score > 0.0:
                scored.append((score, key, item))
        scored.sort(key=lambda row: (-row[0], row[1]))
        for _score, _key, item in scored[:remaining]:
            copy = dict(item)
            copy["_idleKind"] = "frequent"
            result.append(copy)

    return result
