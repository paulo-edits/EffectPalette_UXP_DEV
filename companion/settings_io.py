"""Export and import FX.palette settings bundles as versioned JSON.

Pure Python, Qt-free. Bundles `settings.json` (language, app preferences, hotkeys,
aliases, combos, pins, usage) together with `custom_favorites.json` so users can
back up or migrate their entire configuration in one file.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Mapping

BUNDLE_SCHEMA_VERSION = 1
_ALLOWED_SETTINGS_KEYS = frozenset({
    "language",
    "app",
    "aliases",
    "hotkeys",
    "combos",
    "pins",
    "usage",
})


def build_export_payload(
    settings_data: Mapping | None,
    custom_favorites: list[dict] | None = None,
) -> dict:
    filtered = {
        key: settings_data[key]
        for key in _ALLOWED_SETTINGS_KEYS
        if isinstance(settings_data, Mapping) and key in settings_data
    }
    favorites = [dict(item) for item in (custom_favorites or []) if isinstance(item, Mapping)]
    return {
        "schemaVersion": BUNDLE_SCHEMA_VERSION,
        "exportedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "settings": filtered,
        "customFavorites": favorites,
    }


def export_settings_bundle(
    dest_path: Path,
    *,
    settings_data: Mapping | None,
    custom_favorites: list[dict] | None = None,
) -> dict:
    payload = build_export_payload(settings_data, custom_favorites)
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(dest)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return {
        "ok": True,
        "path": str(dest),
        "keys": sorted(payload["settings"].keys()),
        "favoritesCount": len(payload["customFavorites"]),
    }


def parse_settings_bundle(src_path: Path) -> tuple[dict, list[dict]]:
    raw_text = Path(src_path).read_text(encoding="utf-8")
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Settings backup must be a JSON object.")
    version = data.get("schemaVersion")
    if version is not None and version != BUNDLE_SCHEMA_VERSION:
        raise ValueError(f"Unsupported backup schemaVersion: {version}")

    # Support both wrapped bundle {"schemaVersion": 1, "settings": {...}} and a raw settings.json.
    if "settings" in data:
        settings_block = data.get("settings")
        if not isinstance(settings_block, dict):
            raise ValueError("Backup 'settings' field must be an object.")
        raw_favorites = data.get("customFavorites", [])
    else:
        settings_block = data
        raw_favorites = []

    cleaned_settings = {
        key: settings_block[key]
        for key in _ALLOWED_SETTINGS_KEYS
        if key in settings_block
    }
    if not cleaned_settings and not raw_favorites:
        raise ValueError("Backup file contains no recognized FX.palette settings.")

    cleaned_favorites: list[dict] = []
    if isinstance(raw_favorites, list):
        for entry in raw_favorites:
            if not isinstance(entry, Mapping):
                continue
            media_path = str(entry.get("mediaPath") or "").strip()
            name = str(entry.get("name") or "").strip()
            if media_path and name:
                cleaned_favorites.append({
                    "name": name,
                    "mediaPath": media_path,
                    "category": str(entry.get("category") or "Favoritos"),
                    "favoriteType": str(entry.get("favoriteType") or "media"),
                })

    return cleaned_settings, cleaned_favorites


def backup_file_before_import(target_file: Path) -> str:
    target = Path(target_file)
    if not target.exists():
        return ""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target.with_name(f"{target.name}.bak-{stamp}")
    shutil.copy2(target, backup)
    return str(backup)
