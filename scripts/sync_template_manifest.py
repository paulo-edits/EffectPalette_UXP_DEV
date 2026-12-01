"""Sync assets/template_project/generic_item_templates.json from template_project.prproj.

After slimming or re-saving assets/template_project/template_project.prproj in Premiere Pro
(for example, keeping only the 6 most common resolutions: 1920x1080, 1080x1920, 2560x1440,
3840x2160, 2160x3840, 1080x1080), run this script to update generic_item_templates.json
automatically with the exact remaining sequence GUIDs.

Usage:
    python scripts/sync_template_manifest.py
"""

from __future__ import annotations

import gzip
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = ROOT / "assets" / "template_project"
PRPROJ_PATH = TEMPLATE_DIR / "template_project.prproj"
MANIFEST_PATH = TEMPLATE_DIR / "generic_item_templates.json"

PREFIX_TO_KEY = {
    "AL_TEMPLATE_": "adjustmentLayer",
    "BT_TEMPLATE_": "barsAndTone",
    "BV_TEMPLATE_": "blackVideo",
    "TV_TEMPLATE_": "transparentVideo",
}
SEQ_BLOCK_RE = re.compile(r'<Sequence\s+[^>]*ObjectUID="([^"]+)"[^>]*>(.*?)</Sequence>', re.S)
NAME_RE = re.compile(r"<Name>([^<]+)</Name>")
RES_RE = re.compile(r"^(AL|BT|BV|TV)_TEMPLATE_(\d+)x(\d+)$")


def extract_templates(prproj_path: Path) -> dict[str, list[dict]]:
    raw = prproj_path.read_bytes()
    xml = (
        gzip.decompress(raw).decode("utf-8", errors="replace")
        if raw[:2] == b"\x1f\x8b"
        else raw.decode("utf-8", errors="replace")
    )
    by_key: dict[str, list[dict]] = {key: [] for key in PREFIX_TO_KEY.values()}
    seen_ids: set[str] = set()
    for match in SEQ_BLOCK_RE.finditer(xml):
        seq_uid, body = match.group(1), match.group(2)
        if seq_uid in seen_ids:
            continue
        name_match = NAME_RE.search(body)
        if not name_match:
            continue
        seq_name = name_match.group(1).strip()
        res_match = RES_RE.match(seq_name)
        if not res_match:
            continue
        key = PREFIX_TO_KEY[f"{res_match.group(1)}_TEMPLATE_"]
        seen_ids.add(seq_uid)
        by_key[key].append({
            "name": seq_name,
            "width": int(res_match.group(2)),
            "height": int(res_match.group(3)),
            "sequenceID": seq_uid,
        })
    for entries in by_key.values():
        entries.sort(key=lambda item: (item["width"], item["height"], item["name"]))
    return by_key


def main() -> int:
    if not PRPROJ_PATH.exists():
        print(f"Template project not found: {PRPROJ_PATH}", file=sys.stderr)
        return 1
    by_key = extract_templates(PRPROJ_PATH)
    manifest = {
        key: {
            "projectPath": "template_project/template_project.prproj",
            "templates": entries,
        }
        for key, entries in by_key.items()
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    summary = ", ".join(f"{k}={len(v)}" for k, v in by_key.items())
    print(f"Synced {MANIFEST_PATH.relative_to(ROOT)}: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
