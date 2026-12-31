"""Native Premiere Pro preset application via Windows clipboard XML + Paste Attributes.

Why this exists:
  Premiere's UXP API cannot reconstruct native Bezier keyframe handles without frame-sampling,
  and cannot write opaque `ArbVideoComponentParam` payloads (Sapphire `mocha`, Lumetri curves/LUTs,
  Film Impact / Red Giant private blobs).

How it works:
  1. Reads the exact `<VideoFilterComponent>` subgraph (including exact `<Keyframes>`,
     `<ArbVideoComponentParam>` Base64 blobs, `<PremiereFilterPrivateData>`, and `<InstanceName>`)
     from the user's cached `Effect Presets and Custom Items.prfpset`.
  2. Synthesizes an anonymized `PProAE/Exchange/TrackItem` `<PremiereData Version="3">` XML
     payload and writes it onto the Windows clipboard (without `PPro/MZ/Cookie`, forcing Premiere
     to parse our XML instead of its internal RAM clipboard).
  3. Sends Premiere's `Paste Attributes` shortcut (from `.kys` `cmd.edit.pasteattributes` or
     default `Ctrl+Alt+V`), waits for the modal dialog to finish its first paint, reads the
     checkboxes via fast GDI `BitBlt` (~2ms), ensures only the preset's attributes are checked
     (never clobbering existing Motion/Opacity/Time Remapping unless the preset includes them),
     sets `Scale Attribute Times` to match the preset's `Type`, confirms with `Enter`, and
     restores the user's cursor and clipboard text.
"""

from __future__ import annotations

import base64
import copy
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
import threading
import time
from typing import Callable
import xml.etree.ElementTree as ET
import zlib

from PIL import Image

IS_WINDOWS = sys.platform == "win32"
TICKS_PER_SECOND = 254016000000
CLIPBOARD_FORMAT_TRACKITEM = "PProAE/Exchange/TrackItem"

# Anonymized, self-contained `<PremiereData Version="3">` CopyPasteSequence skeleton
# (zero user/project/media paths; VideoComponentChain ObjectID="66" empty and ready for
# cloned `<VideoFilterComponent>` subgraphs from `.prfpset`).
_TRACKITEM_TEMPLATE_ZLIB_B64 = (
    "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"
    "x2u+KjyfIi+88a+Mn/wv6OvTRQ=="
)

_TEMPLATE_XML_CACHE: str | None = None
_AUDIO_TEMPLATE_XML_CACHE: str | None = None

_AUDIO_TRACKITEM_TEMPLATE_ZLIB_B64 = (
    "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"
    "/wcgD6rB"
)


def _get_trackitem_template_xml() -> str:
    global _TEMPLATE_XML_CACHE
    if _TEMPLATE_XML_CACHE is None:
        raw = zlib.decompress(base64.b64decode(_TRACKITEM_TEMPLATE_ZLIB_B64))
        _TEMPLATE_XML_CACHE = raw.decode("utf-8")
    return _TEMPLATE_XML_CACHE


def _get_audio_trackitem_template_xml() -> str:
    global _AUDIO_TEMPLATE_XML_CACHE
    if _AUDIO_TEMPLATE_XML_CACHE is None:
        raw = zlib.decompress(base64.b64decode(_AUDIO_TRACKITEM_TEMPLATE_ZLIB_B64))
        _AUDIO_TEMPLATE_XML_CACHE = raw.decode("utf-8")
    return _AUDIO_TEMPLATE_XML_CACHE


@dataclass(frozen=True)
class NativeApplyResult:
    ok: bool
    reason: str
    fallback_recommended: bool = True
    toggled: tuple[str, ...] = ()
    apply_ms: int = 0


@dataclass(frozen=True)
class SynthesizedPreset:
    xml_text: str
    preset_name: str
    category: str
    filter_names: tuple[str, ...]
    preset_types: tuple[int, ...]
    scale_times: bool
    has_motion: bool
    has_opacity: bool
    has_time_remap: bool
    has_video_fx: bool
    video_fx_count: int
    has_audio_filters: bool
    audio_fx_count: int
    has_arb_params: bool
    audio_xml_text: str = ""


@dataclass(frozen=True)
class _IndexedPreset:
    name: str
    category: str
    filter_preset_ids: tuple[str, ...]


class _PrfpsetIndex:
    """In-memory index of a single `.prfpset` file for <8ms XML synthesis."""

    def __init__(self, path: Path, mtime_ns: int, size: int) -> None:
        self.path = path
        self.mtime_ns = mtime_ns
        self.size = size
        tree = ET.parse(path)
        root = tree.getroot()
        self.by_id: dict[str, ET.Element] = {
            el.attrib["ObjectID"]: el for el in root if "ObjectID" in el.attrib
        }
        self._by_name_cat: dict[tuple[str, str], _IndexedPreset] = {}
        self._by_name: dict[str, list[_IndexedPreset]] = {}

        root_bin = None
        for el in root:
            if el.tag == "BinTreeItem":
                if (el.findtext("./TreeItemBase/Name") or "").strip() == "Presets":
                    root_bin = el
                    break
        if root_bin is not None:
            self._walk(root_bin, [])

    def _walk(self, bin_el: ET.Element, cats: list[str]) -> None:
        items_el = bin_el.find("Items")
        if items_el is None:
            return
        for item in items_el.findall("Item"):
            ref = item.attrib.get("ObjectRef")
            el = self.by_id.get(ref or "")
            if el is None:
                continue
            if el.tag == "BinTreeItem":
                nm = (el.findtext("./TreeItemBase/Name") or "?").strip()
                self._walk(el, cats + [nm])
            elif el.tag == "TreeItem":
                nm = (el.findtext("./TreeItemBase/Name") or "").strip()
                data_ref = el.find("./TreeItemBase/Data")
                if not nm or data_ref is None:
                    continue
                data_el = self.by_id.get(data_ref.attrib.get("ObjectRef", ""))
                if data_el is None:
                    continue
                fp_ids = tuple(
                    fp_ref.attrib["ObjectRef"]
                    for fp_ref in data_el.findall("./FilterPresets/FilterPreset")
                    if fp_ref.attrib.get("ObjectRef") in self.by_id
                )
                if not fp_ids:
                    continue
                cat = " > ".join(cats)
                entry = _IndexedPreset(name=nm, category=cat, filter_preset_ids=fp_ids)
                key = (nm.lower(), cat.lower())
                if key not in self._by_name_cat:
                    self._by_name_cat[key] = entry
                self._by_name.setdefault(nm.lower(), []).append(entry)

    def lookup(self, preset_name: str, preset_category: str = "") -> _IndexedPreset | None:
        nm_key = preset_name.strip().lower()
        cat_key = preset_category.strip().lower()
        if not nm_key:
            return None
        if cat_key:
            hit = self._by_name_cat.get((nm_key, cat_key))
            if hit is not None:
                return hit
        candidates = self._by_name.get(nm_key) or []
        if not candidates:
            return None
        if not cat_key:
            # Prefer top-level (empty category) if exact match exists, else first.
            for cand in candidates:
                if not cand.category:
                    return cand
            return candidates[0]
        if len(candidates) == 1:
            return candidates[0]
        return None


_cache_lock = threading.Lock()
_cached_index: _PrfpsetIndex | None = None


def _locate_prfpset_file(preferred_version: str | None = None) -> Path | None:
    try:
        from uxp_execution_adapter import find_prfpset_file
        found = find_prfpset_file(preferred_version=preferred_version)
        if found is not None and found.exists():
            return found
    except Exception:
        pass
    docs = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents"
    root = docs / "Adobe" / "Premiere Pro"
    if not root.exists():
        return None
    try:
        candidates = sorted(
            root.glob("*/Profile-*/Effect Presets and Custom Items.prfpset"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return None
    if not candidates:
        return None
    if preferred_version:
        major = str(preferred_version).split(".", 1)[0]
        scoped = [p for p in candidates if p.parents[1].name.split(".", 1)[0] == major]
        if scoped:
            return scoped[0]
    return candidates[0]


def get_prfpset_index(
    prfpset_path: Path | None = None,
    preferred_version: str | None = None,
) -> _PrfpsetIndex | None:
    global _cached_index
    path = prfpset_path if prfpset_path is not None else _locate_prfpset_file(preferred_version)
    if path is None or not path.exists():
        return None
    try:
        st = path.stat()
    except OSError:
        return None
    with _cache_lock:
        if (
            _cached_index is not None
            and _cached_index.path == path
            and _cached_index.mtime_ns == st.st_mtime_ns
            and _cached_index.size == st.st_size
        ):
            return _cached_index
    try:
        fresh = _PrfpsetIndex(path, st.st_mtime_ns, st.st_size)
    except (OSError, ET.ParseError):
        return None
    with _cache_lock:
        _cached_index = fresh
    return fresh


def warmup_preset_cache(preferred_version: str | None = None) -> None:
    """Parse and cache the active `.prfpset` in a daemon thread so the first apply is instant."""
    def _run() -> None:
        try:
            get_prfpset_index(preferred_version=preferred_version)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def _audio_channel_count(comp: ET.Element) -> int | None:
    raw = (comp.findtext("ChannelConfigData") or "").strip()
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        in_list = parsed.get("in") if isinstance(parsed, dict) else None
        if isinstance(in_list, list) and in_list and isinstance(in_list[0], dict):
            layout = in_list[0].get("layout")
            if isinstance(layout, list):
                return len(layout)
    except Exception:
        return None
    return None


def _dedupe_audio_filter_presets(
    audio_entries: list[tuple[ET.Element, ET.Element]],
) -> list[tuple[ET.Element, ET.Element]]:
    """Collapse Premiere's per-channel-layout audio filter variants (mono/stereo/5.1) to one per effect.

    Prefers the 2-channel (stereo) variant to match our stereo AudioComponentChain template.
    """
    grouped: dict[tuple[str, str, str], list[tuple[ET.Element, ET.Element]]] = {}
    order: list[tuple[str, str, str]] = []
    for fp, comp in audio_entries:
        match_name = (comp.findtext("FilterMatchName") or fp.findtext("FilterMatchName") or "").strip()
        comp_inner = comp.find("./AudioComponent/Component")
        disp = (comp_inner.findtext("DisplayName") if comp_inner is not None else "") or ""
        inst = (comp_inner.findtext("InstanceName") if comp_inner is not None else "") or ""
        key = (match_name, disp.strip(), inst.strip())
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append((fp, comp))

    chosen: list[tuple[ET.Element, ET.Element]] = []
    for key in order:
        variants = grouped[key]
        best = variants[0]
        for cand in variants:
            if _audio_channel_count(cand[1]) == 2:
                best = cand
                break
        chosen.append(best)
    return chosen


def _clone_subgraphs_into_template(
    tpl_root: ET.Element,
    by_id: dict[str, ET.Element],
    entries: list[tuple[ET.Element, ET.Element]],
) -> tuple[list[tuple[ET.Element, ET.Element, str]], list[ET.Element]]:
    """Clone each `(fp, comp)` entry and all transitive `ObjectRef` children into `tpl_root`."""
    max_id = 0
    for child in tpl_root:
        oid_str = child.attrib.get("ObjectID")
        if oid_str and oid_str.isdigit():
            max_id = max(max_id, int(oid_str))

    next_id = max_id + 1
    id_map: dict[str, str] = {}
    cloned_elements: list[ET.Element] = []

    def clone_subgraph(src_oid: str) -> str:
        if src_oid in id_map:
            return id_map[src_oid]
        nonlocal next_id
        new_oid = str(next_id)
        next_id += 1
        id_map[src_oid] = new_oid

        cloned = copy.deepcopy(by_id[src_oid])
        cloned.attrib["ObjectID"] = new_oid
        cloned_elements.append(cloned)
        for desc in cloned.iter():
            ref = desc.attrib.get("ObjectRef")
            if ref and ref in by_id:
                desc.attrib["ObjectRef"] = clone_subgraph(ref)
        return new_oid

    result_pairs: list[tuple[ET.Element, ET.Element, str]] = []
    for fp, comp in entries:
        new_oid = clone_subgraph(comp.attrib["ObjectID"])
        cloned_comp = next(e for e in cloned_elements if e.attrib.get("ObjectID") == new_oid)
        result_pairs.append((fp, cloned_comp, new_oid))
    return result_pairs, cloned_elements


def synthesize_trackitem_xml(
    by_id: dict[str, ET.Element],
    filter_preset_ids: tuple[str, ...] | list[str],
    preset_name: str,
    category: str = "",
    template_xml: str | None = None,
    target_duration_ticks: int | None = None,
    match_clip_duration: bool = False,
) -> SynthesizedPreset | None:
    """Clone a preset's Video and/or Audio filter subgraph(s) into `PProAE/Exchange/TrackItem` XML.

    Premiere's `Paste Attributes` reads only the first TrackItem from `PProAE/Exchange/TrackItem`
    when `PPro/MZ/Cookie` is absent:
      - Video filters are packed into a Video-only TrackItem (`xml_text`).
      - Audio filters are packed into an Audio-only TrackItem (`audio_xml_text`, with zero
        VideoClipTrackItem so Audio Attributes enable cleanly even on linked V+A clips).
      - Mixed V+A presets populate both `xml_text` and `audio_xml_text` for 2 sequential pastes.
    """
    video_entries: list[tuple[ET.Element, ET.Element]] = []
    raw_audio_entries: list[tuple[ET.Element, ET.Element]] = []

    for fp_id in filter_preset_ids:
        fp = by_id.get(fp_id)
        if fp is None:
            continue
        comp_ref = fp.find("Component")
        if comp_ref is None:
            continue
        comp_oid = comp_ref.attrib.get("ObjectRef", "")
        comp = by_id.get(comp_oid)
        if comp is None:
            continue
        if comp.tag == "AudioFilterComponent":
            raw_audio_entries.append((fp, comp))
        elif comp.tag == "VideoFilterComponent":
            video_entries.append((fp, comp))

    audio_entries = _dedupe_audio_filter_presets(raw_audio_entries)
    if not video_entries and not audio_entries:
        return None

    filter_names: list[str] = []
    preset_types: list[int] = []
    has_motion = False
    has_opacity = False
    has_time_remap = False
    has_video_fx = False
    video_fx_count = 0
    has_arb_params = False
    anchor_in: int | None = None
    anchor_out: int | None = None

    def _record_timing(fp: ET.Element) -> None:
        nonlocal anchor_in, anchor_out
        raw_type = (fp.findtext("Type") or "").strip()
        if raw_type.isdigit():
            preset_types.append(int(raw_type))
        raw_in = (fp.findtext("AnchorInPoint") or "").strip()
        raw_out = (fp.findtext("AnchorOutPoint") or "").strip()
        if raw_in.lstrip("-").isdigit():
            val = int(raw_in)
            anchor_in = val if anchor_in is None else min(anchor_in, val)
        if raw_out.lstrip("-").isdigit():
            val = int(raw_out)
            anchor_out = val if anchor_out is None else max(anchor_out, val)

    for fp, _ in video_entries:
        _record_timing(fp)
    for fp, _ in audio_entries:
        _record_timing(fp)

    primary_type = preset_types[0] if preset_types else 1
    in_ticks = anchor_in if anchor_in is not None else 0
    if anchor_out is not None and anchor_out > in_ticks:
        out_ticks = anchor_out
    else:
        out_ticks = in_ticks + 5 * TICKS_PER_SECOND

    # Anchor to Out Point (Type == 2): if target duration is known, shift InPoint so AnchorOutPoint
    # aligns exactly with the target clip's out point when pasted with Scale Attribute Times OFF.
    if primary_type == 2 and target_duration_ticks and target_duration_ticks > 0:
        in_ticks = max(0, out_ticks - target_duration_ticks)
    elif match_clip_duration and primary_type == 1 and target_duration_ticks and target_duration_ticks > 0:
        # Match source clip duration to target clip duration so Paste Attributes applies a 1.0x
        # time scale even when "Scale Attribute Times" cannot be toggled off (e.g. Wine/DXVK).
        out_ticks = in_ticks + target_duration_ticks

    dur_ticks = max(1, out_ticks - in_ticks)
    media_duration = max(10973491200000000, out_ticks + 10 * TICKS_PER_SECOND)

    video_xml = ""
    if video_entries:
        # Partition into intrinsic (Motion/Opacity/Time Remapping) and standard video FX.
        # Real Premiere Pro 27 clipboard XML (`PProAE/Exchange/TrackItem`) stores standard video
        # effects bottom-to-top in BOTH `VideoComponentChain` (`Index=0..N`) AND `ObjectID` /
        # document order, while assigning `<Component><ID>` top-to-bottom (lowest ID = top effect
        # in Effect Controls, highest ID = bottom effect).
        intrinsic_entries: list[tuple[ET.Element, ET.Element]] = []
        fx_entries: list[tuple[ET.Element, ET.Element]] = []
        for fp, comp in video_entries:
            mn = (comp.findtext("MatchName") or fp.findtext("FilterMatchName") or "").strip()
            mn_low = mn.lower()
            if mn == "AE.ADBE Motion" or mn == "AE.ADBE Opacity" or "time remap" in mn_low or "timeremap" in mn_low:
                intrinsic_entries.append((fp, comp))
            else:
                fx_entries.append((fp, comp))
        clone_order = intrinsic_entries + list(reversed(fx_entries))

        tpl_root = ET.fromstring(template_xml if template_xml is not None else _get_trackitem_template_xml())
        pairs, cloned_elements = _clone_subgraphs_into_template(tpl_root, by_id, clone_order)
        cloned_by_oid = {
            el.attrib["ObjectID"]: el for el in cloned_elements if "ObjectID" in el.attrib
        }
        video_refs: list[str] = []
        # Assign Component/ID in Effect Controls top-to-bottom order (lowest ID = top-most FX).
        # Build filter_names in original `.prfpset` order so callers/logs match the preset.
        id_assign_order = pairs[: len(intrinsic_entries)] + list(reversed(pairs[len(intrinsic_entries) :]))
        comp_id_counter = 10

        def _assign_subcomponent_ids(comp_el: ET.Element, visited: set[str]) -> None:
            nonlocal comp_id_counter
            sub_container = comp_el.find("SubComponents")
            if sub_container is None:
                return
            for sub_ref_el in sub_container.findall("SubComponent"):
                sub_oid = sub_ref_el.attrib.get("ObjectRef", "")
                if not sub_oid or sub_oid in visited:
                    continue
                visited.add(sub_oid)
                sub_el = cloned_by_oid.get(sub_oid)
                if sub_el is None:
                    continue
                sub_inner = sub_el.find("Component")
                if sub_inner is not None:
                    sub_id_el = sub_inner.find("ID")
                    if sub_id_el is None:
                        sub_id_el = ET.SubElement(sub_inner, "ID")
                    sub_id_el.text = str(comp_id_counter)
                    comp_id_counter += 1
                _assign_subcomponent_ids(sub_el, visited)

        visited_sub_oids: set[str] = set()
        for fp, cloned_comp, _new_oid in id_assign_order:
            comp_inner = cloned_comp.find("Component")
            if comp_inner is not None:
                id_el = comp_inner.find("ID")
                if id_el is None:
                    id_el = ET.SubElement(comp_inner, "ID")
                id_el.text = str(comp_id_counter)
                comp_id_counter += 1
            _assign_subcomponent_ids(cloned_comp, visited_sub_oids)

            match_name = (
                cloned_comp.findtext("MatchName")
                or fp.findtext("FilterMatchName")
                or ""
            ).strip()
            if cloned_comp.find("MatchName") is None and match_name:
                ET.SubElement(cloned_comp, "MatchName").text = match_name

            match_low = match_name.lower()
            if match_name == "AE.ADBE Motion":
                has_motion = True
            elif match_name == "AE.ADBE Opacity":
                has_opacity = True
            elif "time remap" in match_low or "timeremap" in match_low:
                has_time_remap = True
            else:
                has_video_fx = True
                video_fx_count += 1

        for fp, comp in video_entries:
            ci = comp.find("Component")
            disp = (ci.findtext("DisplayName") or "").strip() if ci is not None else ""
            mn = (comp.findtext("MatchName") or fp.findtext("FilterMatchName") or "").strip()
            filter_names.append(disp or mn or "?")

        # VideoComponentChain Components follow `clone_order` (intrinsic first, FX bottom-to-top).
        video_refs = [new_oid for _fp, _comp, new_oid in pairs]

        for el in cloned_elements:
            if el.tag == "ArbVideoComponentParam":
                has_arb_params = True
                break

        for child in tpl_root:
            oid = child.attrib.get("ObjectID")
            if oid == "66" and child.tag == "VideoComponentChain":
                for tag in ("DefaultOpacity", "DefaultOpacityComponentID"):
                    el = child.find(tag)
                    if el is not None:
                        child.remove(el)
                comps = child.find("./ComponentChain/Components")
                if comps is not None:
                    comps[:] = []
                    for idx, ref_id in enumerate(video_refs):
                        c = ET.SubElement(comps, "Component")
                        c.attrib["Index"] = str(idx)
                        c.attrib["ObjectRef"] = ref_id
            elif oid == "62" and child.tag == "VideoClipTrackItem":
                ti = child.find("./ClipTrackItem/TrackItem")
                if ti is not None:
                    if ti.find("Start") is not None:
                        ti.find("Start").text = "0"
                    if ti.find("End") is not None:
                        ti.find("End").text = str(dur_ticks)
            elif oid == "72" and child.tag == "VideoClip":
                cl = child.find("Clip")
                if cl is not None:
                    if cl.find("InPoint") is not None:
                        cl.find("InPoint").text = str(in_ticks)
                    if cl.find("OutPoint") is not None:
                        cl.find("OutPoint").text = str(out_ticks)
            elif oid == "53" and child.tag == "VideoMediaSource":
                if child.find("OriginalDuration") is not None:
                    child.find("OriginalDuration").text = str(media_duration)
            elif oid == "59" and child.tag == "VideoStream":
                if child.find("Duration") is not None:
                    child.find("Duration").text = str(media_duration)

        for el in cloned_elements:
            tpl_root.append(el)
        video_xml = '<?xml version="1.0" encoding="UTF-8" ?>\n' + ET.tostring(tpl_root, encoding="unicode") + "\n"

    audio_xml = ""
    if audio_entries:
        aud_root = ET.fromstring(_get_audio_trackitem_template_xml())
        pairs, cloned_elements = _clone_subgraphs_into_template(aud_root, by_id, audio_entries)
        audio_refs: list[str] = []
        audio_comp_id = 10
        for fp, cloned_comp, new_oid in pairs:
            comp_inner = cloned_comp.find("./AudioComponent/Component")
            if comp_inner is not None:
                id_el = comp_inner.find("ID")
                if id_el is None:
                    id_el = ET.SubElement(comp_inner, "ID")
                id_el.text = str(audio_comp_id)
                audio_comp_id += 1
                disp = (
                    (comp_inner.findtext("InstanceName") or "").strip()
                    or (comp_inner.findtext("DisplayName") or "").strip()
                )
            else:
                disp = ""

            match_name = (
                cloned_comp.findtext("FilterMatchName")
                or fp.findtext("FilterMatchName")
                or ""
            ).strip()
            if cloned_comp.find("FilterMatchName") is None and match_name:
                ET.SubElement(cloned_comp, "FilterMatchName").text = match_name

            filter_names.append(disp or match_name or "AudioEffect")
            audio_refs.append(new_oid)

        for el in cloned_elements:
            if el.find("OpaqueData") is not None:
                has_arb_params = True
                break

        for child in aud_root:
            oid = child.attrib.get("ObjectID")
            if oid == "76" and child.tag == "AudioComponentChain":
                comps = child.find("./ComponentChain/Components")
                if comps is not None:
                    comps[:] = []
                    for idx, ref_id in enumerate(audio_refs):
                        c = ET.SubElement(comps, "Component")
                        c.attrib["Index"] = str(idx)
                        c.attrib["ObjectRef"] = ref_id
            elif oid == "69" and child.tag == "AudioClipTrackItem":
                ti = child.find("./ClipTrackItem/TrackItem")
                if ti is not None:
                    if ti.find("Start") is not None:
                        ti.find("Start").text = "0"
                    if ti.find("End") is not None:
                        ti.find("End").text = str(dur_ticks)
            elif oid == "85" and child.tag == "AudioClip":
                cl = child.find("Clip")
                if cl is not None:
                    if cl.find("InPoint") is not None:
                        cl.find("InPoint").text = str(in_ticks)
                    if cl.find("OutPoint") is not None:
                        cl.find("OutPoint").text = str(out_ticks)
            elif child.tag == "AudioMediaSource":
                if child.find("OriginalDuration") is not None:
                    child.find("OriginalDuration").text = str(media_duration)
            elif child.tag == "AudioStream":
                if child.find("Duration") is not None:
                    child.find("Duration").text = str(media_duration)

        for el in cloned_elements:
            aud_root.append(el)
        audio_xml = '<?xml version="1.0" encoding="UTF-8" ?>\n' + ET.tostring(aud_root, encoding="unicode") + "\n"

    return SynthesizedPreset(
        xml_text=video_xml or audio_xml,
        audio_xml_text=audio_xml,
        preset_name=preset_name,
        category=category,
        filter_names=tuple(filter_names),
        preset_types=tuple(preset_types),
        scale_times=(primary_type == 0),
        has_motion=has_motion,
        has_opacity=has_opacity,
        has_time_remap=has_time_remap,
        has_video_fx=has_video_fx,
        video_fx_count=video_fx_count,
        has_audio_filters=bool(audio_entries),
        audio_fx_count=len(audio_entries),
        has_arb_params=has_arb_params,
    )


# ---------------------------------------------------------------------------
# Paste Attributes checkbox classifier (pure PIL, DPI/language-independent)
# ---------------------------------------------------------------------------

# Expected fractional centers (fx, fy) inside Paste Attributes' OS_ViewContainer.
# `classify_paste_attributes_checkboxes` refines each center to the exact rendered square border
# within +/- 0.9 * box_side, handling 100%-200% DPI scaling and minor Premiere version padding shifts.
PASTE_ATTR_CHECKBOX_SPECS: tuple[tuple[str, float, float], ...] = (
    ("scale_times", 0.070, 0.041),
    ("motion", 0.096, 0.122),
    ("vector_motion", 0.096, 0.153),
    ("opacity", 0.096, 0.184),
    ("time_remapping", 0.096, 0.215),
    ("unassigned_masks", 0.096, 0.246),
    ("video_effects", 0.096, 0.281),
    ("video_effect_row0", 0.192, 0.322),
    ("audio_volume", 0.096, 0.495),
    ("audio_channel_volume", 0.096, 0.526),
    ("audio_panner", 0.096, 0.557),
    ("audio_enhance", 0.096, 0.588),
    ("audio_effects", 0.096, 0.623),
    ("audio_effect_row0", 0.195, 0.663),
    ("essential_sound", 0.096, 0.778),
)


def classify_paste_attributes_checkboxes(img: Image.Image) -> dict[str, dict]:
    """Detect and classify every checkbox inside Paste Attributes' `OS_ViewContainer`.

    Returns `{name: {"cx": int, "cy": int, "state": str, "border": float, "inner": float}}`
    where `state` is one of `"checked"`, `"indeterminate"`, `"unchecked"`, `"disabled"`.
    """
    rgb = img.convert("RGB")
    w, h = rgb.size
    if w < 100 or h < 200:
        return {}
    px = rgb.load()

    # Sample the empty right margin inside Video/Audio group boxes for dialog background luminance.
    bg_samples = [
        sum(px[min(w - 1, int(w * 0.85)), min(h - 1, int(h * fy))])
        for fy in (0.12, 0.18, 0.24, 0.50)
    ]
    bg_lum = sorted(bg_samples)[len(bg_samples) // 2]

    box_side = max(8, min(28, round(w * 0.031)))
    half = box_side // 2
    search_r = max(4, round(box_side * 0.9))

    results: dict[str, dict] = {}
    for name, fx, fy in PASTE_ATTR_CHECKBOX_SPECS:
        est_x = int(round(w * fx))
        est_y = int(round(h * fy))
        best_score = -1e9
        best_cx, best_cy = est_x, est_y

        y_lo = max(half + 1, est_y - search_r)
        y_hi = min(h - half - 2, est_y + search_r)
        x_lo = max(half + 1, est_x - search_r)
        x_hi = min(w - half - 2, est_x + search_r)

        for cy in range(y_lo, y_hi + 1):
            y0 = cy - half
            y1 = y0 + box_side - 1
            out_y0 = max(0, y0 - 2)
            out_y1 = min(h - 1, y1 + 2)
            for cx in range(x_lo, x_hi + 1):
                x0 = cx - half
                x1 = x0 + box_side - 1
                top_b = sum(sum(px[x, y0]) for x in range(x0, x1 + 1)) / box_side
                bot_b = sum(sum(px[x, y1]) for x in range(x0, x1 + 1)) / box_side
                left_b = sum(sum(px[x0, y]) for y in range(y0, y1 + 1)) / box_side
                right_b = sum(sum(px[x1, y]) for y in range(y0, y1 + 1)) / box_side
                border = (top_b + bot_b + left_b + right_b) / 4.0
                outside = (
                    sum(sum(px[x, out_y0]) for x in range(x0, x1 + 1))
                    + sum(sum(px[x, out_y1]) for x in range(x0, x1 + 1))
                ) / (2.0 * box_side)
                score = (border - outside) - 1.5 * (abs(cx - est_x) + abs(cy - est_y))
                if score > best_score:
                    best_score = score
                    best_cx, best_cy = cx, cy

        x0 = max(0, best_cx - half)
        y0 = max(0, best_cy - half)
        x1 = min(w - 1, x0 + box_side - 1)
        y1 = min(h - 1, y0 + box_side - 1)
        span_x = max(1, x1 - x0 + 1)
        border = (
            sum(sum(px[x, y0]) for x in range(x0, x1 + 1))
            + sum(sum(px[x, y1]) for x in range(x0, x1 + 1))
        ) / (2.0 * span_x)

        pad = max(2, box_side // 4)
        in_x0, in_x1 = min(x1, x0 + pad), max(x0, x1 - pad)
        in_y0, in_y1 = min(y1, y0 + pad), max(y0, y1 - pad)
        in_pixels = [
            sum(px[x, y])
            for y in range(in_y0, in_y1 + 1)
            for x in range(in_x0, in_x1 + 1)
        ]
        inner = sum(in_pixels) / max(1, len(in_pixels))

        # Relative luminance delta above background works across both dark & light Premiere themes.
        inner_delta = abs(inner - bg_lum)
        border_delta = abs(border - bg_lum)
        if inner_delta > 210:
            state = "checked"
        elif inner_delta > 70 and border_delta > 220:
            state = "indeterminate"
        elif border_delta > 260:
            state = "unchecked"
        else:
            state = "disabled"

        results[name] = {
            "cx": best_cx,
            "cy": best_cy,
            "state": state,
            "border": round(border, 1),
            "inner": round(inner, 1),
            "bg": round(bg_lum, 1),
        }
    return results


def is_paste_attributes_painted(boxes: dict[str, dict]) -> bool:
    """Return True once the Paste Attributes dialog has finished painting at full opacity.

    Prevents reading an unpainted or half-transparent DWM fade-in frame (where checked boxes
    can appear dim and be misclassified as indeterminate/unchecked).
    """
    if not boxes:
        return False
    enabled_count = sum(
        1 for info in boxes.values() if info.get("state") in ("checked", "unchecked", "indeterminate")
    )
    max_border_delta = max(
        (abs(float(info.get("border", 0.0)) - float(info.get("bg", 0.0))) for info in boxes.values()),
        default=0.0,
    )
    return enabled_count >= 3 and max_border_delta >= 340.0


# ---------------------------------------------------------------------------
# Win32 clipboard, GDI BitBlt, window lookup, and input synthesis
# ---------------------------------------------------------------------------

if IS_WINDOWS:
    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
    _gdi32 = ctypes.windll.gdi32

    _user32.RegisterClipboardFormatW.argtypes = [ctypes.c_wchar_p]
    _user32.RegisterClipboardFormatW.restype = ctypes.c_uint
    _user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    _user32.OpenClipboard.restype = ctypes.c_bool
    _user32.EmptyClipboard.argtypes = []
    _user32.EmptyClipboard.restype = ctypes.c_bool
    _user32.GetClipboardData.argtypes = [ctypes.c_uint]
    _user32.GetClipboardData.restype = ctypes.c_void_p
    _user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    _user32.SetClipboardData.restype = ctypes.c_void_p
    _user32.CloseClipboard.argtypes = []
    _user32.CloseClipboard.restype = ctypes.c_bool
    _user32.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint]
    _user32.IsClipboardFormatAvailable.restype = ctypes.c_bool

    _user32.GetDC.argtypes = [ctypes.c_void_p]
    _user32.GetDC.restype = ctypes.c_void_p
    _user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _user32.ReleaseDC.restype = ctypes.c_int
    _user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    _user32.SetCursorPos.restype = ctypes.c_bool
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    _user32.GetCursorPos.restype = ctypes.c_bool
    _user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    _user32.SetForegroundWindow.restype = ctypes.c_bool
    _user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    _user32.IsWindowVisible.restype = ctypes.c_bool
    _user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]
    _user32.GetWindowRect.restype = ctypes.c_bool
    _user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    _user32.GetWindow.restype = ctypes.c_void_p
    _user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int

    _kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = ctypes.c_void_p
    _kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalUnlock.restype = ctypes.c_bool

    _gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    _gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
    _gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    _gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
    _gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _gdi32.SelectObject.restype = ctypes.c_void_p
    _gdi32.BitBlt.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_uint,
    ]
    _gdi32.BitBlt.restype = ctypes.c_bool
    _gdi32.GetDIBits.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint,
    ]
    _gdi32.GetDIBits.restype = ctypes.c_int
    _gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    _gdi32.DeleteObject.restype = ctypes.c_bool
    _gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
    _gdi32.DeleteDC.restype = ctypes.c_bool

    _GMEM_MOVEABLE = 0x0002
    _CF_UNICODETEXT = 13
    _SRCCOPY = 0x00CC0020
    _INPUT_MOUSE = 0
    _INPUT_KEYBOARD = 1
    _KEYEVENTF_KEYUP = 0x0002
    _MOUSEEVENTF_LEFTDOWN = 0x0002
    _MOUSEEVENTF_LEFTUP = 0x0004
    _GW_OWNER = 4

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ctypes.c_void_p),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ctypes.c_void_p),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_ushort), ("wParamH", ctypes.c_ushort)]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", ctypes.c_ulong), ("u", _INPUT_UNION)]

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", ctypes.c_uint32),
            ("biWidth", ctypes.c_int32),
            ("biHeight", ctypes.c_int32),
            ("biPlanes", ctypes.c_uint16),
            ("biBitCount", ctypes.c_uint16),
            ("biCompression", ctypes.c_uint32),
            ("biSizeImage", ctypes.c_uint32),
            ("biXPelsPerMeter", ctypes.c_int32),
            ("biYPelsPerMeter", ctypes.c_int32),
            ("biClrUsed", ctypes.c_uint32),
            ("biClrImportant", ctypes.c_uint32),
        ]

    class _BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", ctypes.c_uint32 * 3)]


def _open_clipboard_retry(attempts: int = 8, delay_s: float = 0.012) -> bool:
    for _ in range(attempts):
        if _user32.OpenClipboard(None):
            return True
        time.sleep(delay_s)
    return False


def _read_clipboard_text() -> str | None:
    if not IS_WINDOWS or not _user32.IsClipboardFormatAvailable(_CF_UNICODETEXT):
        return None
    if not _open_clipboard_retry():
        return None
    try:
        handle = _user32.GetClipboardData(_CF_UNICODETEXT)
        if not handle:
            return None
        ptr = _kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            _kernel32.GlobalUnlock(handle)
    finally:
        _user32.CloseClipboard()


def _write_clipboard_text(text: str) -> bool:
    if not IS_WINDOWS:
        return False
    data = (text + "\x00").encode("utf-16-le")
    if not _open_clipboard_retry():
        return False
    try:
        _user32.EmptyClipboard()
        hmem = _kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(data))
        if not hmem:
            return False
        ptr = _kernel32.GlobalLock(hmem)
        if not ptr:
            return False
        try:
            ctypes.memmove(ptr, data, len(data))
        finally:
            _kernel32.GlobalUnlock(hmem)
        return bool(_user32.SetClipboardData(_CF_UNICODETEXT, hmem))
    finally:
        _user32.CloseClipboard()


def _write_clipboard_trackitem(xml_text: str) -> bool:
    if not IS_WINDOWS:
        return False
    payload = xml_text.encode("utf-8")
    fmt_id = _user32.RegisterClipboardFormatW(CLIPBOARD_FORMAT_TRACKITEM)
    if not fmt_id:
        return False
    if not _open_clipboard_retry():
        return False
    try:
        _user32.EmptyClipboard()
        hmem = _kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(payload))
        if not hmem:
            return False
        ptr = _kernel32.GlobalLock(hmem)
        if not ptr:
            return False
        try:
            ctypes.memmove(ptr, payload, len(payload))
        finally:
            _kernel32.GlobalUnlock(hmem)
        return bool(_user32.SetClipboardData(fmt_id, hmem))
    finally:
        _user32.CloseClipboard()


def _grab_screen_rect(left: int, top: int, right: int, bottom: int) -> Image.Image:
    w = max(1, right - left)
    h = max(1, bottom - top)
    hdc_screen = _user32.GetDC(None)
    hdc_mem = _gdi32.CreateCompatibleDC(hdc_screen)
    hbmp = _gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
    old = _gdi32.SelectObject(hdc_mem, hbmp)
    try:
        _gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, left, top, _SRCCOPY)
        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        buf = ctypes.create_string_buffer(w * h * 4)
        _gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)
        return Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1).copy()
    finally:
        _gdi32.SelectObject(hdc_mem, old)
        _gdi32.DeleteObject(hbmp)
        _gdi32.DeleteDC(hdc_mem)
        _user32.ReleaseDC(None, hdc_screen)


def _send_vks(*vks: int) -> None:
    inputs = []
    for vk in vks:
        inp = _INPUT(type=_INPUT_KEYBOARD)
        inp.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=None)
        inputs.append(inp)
    for vk in reversed(vks):
        inp = _INPUT(type=_INPUT_KEYBOARD)
        inp.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=_KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)
        inputs.append(inp)
    arr = (_INPUT * len(inputs))(*inputs)
    _user32.SendInput(len(inputs), ctypes.byref(arr), ctypes.sizeof(_INPUT))


def _click_screen(x: int, y: int) -> None:
    _user32.SetCursorPos(int(x), int(y))
    time.sleep(0.012)
    down = _INPUT(type=_INPUT_MOUSE)
    down.mi = _MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=_MOUSEEVENTF_LEFTDOWN, time=0, dwExtraInfo=None)
    up = _INPUT(type=_INPUT_MOUSE)
    up.mi = _MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=_MOUSEEVENTF_LEFTUP, time=0, dwExtraInfo=None)
    arr = (_INPUT * 2)(down, up)
    _user32.SendInput(2, ctypes.byref(arr), ctypes.sizeof(_INPUT))
    time.sleep(0.018)


def _find_paste_attributes_dialog(premiere_pid: int) -> tuple[int, int] | None:
    """Find Premiere's Paste Attributes modal dialog and its `OS_ViewContainer` child."""
    found: list[tuple[int, int]] = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    EnumChildProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        if not _user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) != premiere_pid:
            return True
        rect = wintypes.RECT()
        _user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        if w < 180 or h < 340 or not (0.40 <= (w / max(1, h)) <= 0.64):
            return True

        buf = ctypes.create_unicode_buffer(256)
        _user32.GetWindowTextW(hwnd, buf, 256)
        title = buf.value.strip().lower()
        is_known_title = (
            "paste attributes" in title
            or "colar atributos" in title
            or "pegar atributos" in title
            or "coller les attributs" in title
            or "attribute einfügen" in title
        )
        is_owned_modal = bool(_user32.GetWindow(hwnd, _GW_OWNER))
        if not (is_known_title or is_owned_modal):
            return True

        containers: list[int] = []

        def ccb(chwnd, _clp):
            cbuf = ctypes.create_unicode_buffer(256)
            _user32.GetWindowTextW(chwnd, cbuf, 256)
            if cbuf.value == "OS_ViewContainer":
                containers.append(int(chwnd))
                return False
            return True

        _user32.EnumChildWindows(hwnd, EnumChildProc(ccb), 0)
        if containers:
            found.append((int(hwnd), containers[0]))
            return False
        return True

    _user32.EnumWindows(EnumWindowsProc(cb), 0)
    return found[0] if found else None


class NativePresetApplicator:
    """Applies Premiere Pro effect presets natively via `PProAE/Exchange/TrackItem` + Paste Attributes."""

    def __init__(self) -> None:
        self._apply_lock = threading.Lock()

    def apply_preset(
        self,
        premiere_hwnd: int,
        preset_name: str,
        preset_category: str = "",
        selected_clip_count: int | None = None,
        preferred_version: str | None = None,
        paste_attributes_shortcut: Callable[[], bool] | None = None,
        focus_timeline_shortcut: Callable[[], bool] | None = None,
        target_duration_ticks: int | None = None,
    ) -> NativeApplyResult:
        if not IS_WINDOWS:
            return NativeApplyResult(ok=False, reason="not_windows", fallback_recommended=True)
        if not premiere_hwnd:
            return NativeApplyResult(ok=False, reason="no_premiere_hwnd", fallback_recommended=True)
        if selected_clip_count == 0:
            return NativeApplyResult(ok=False, reason="no_selected_clips", fallback_recommended=False)

        with self._apply_lock:
            res = self._apply_preset_locked(
                premiere_hwnd=int(premiere_hwnd),
                preset_name=preset_name,
                preset_category=preset_category,
                preferred_version=preferred_version,
                paste_attributes_shortcut=paste_attributes_shortcut,
                focus_timeline_shortcut=focus_timeline_shortcut,
                target_duration_ticks=target_duration_ticks,
            )
            if not res.ok:
                print(
                    f"[NativePreset] FALLBACK reason={res.reason} preset={preset_name!r} "
                    f"cat={preset_category!r}",
                    flush=True,
                )
            return res

    def _apply_preset_locked(
        self,
        premiere_hwnd: int,
        preset_name: str,
        preset_category: str,
        preferred_version: str | None,
        paste_attributes_shortcut: Callable[[], bool] | None,
        focus_timeline_shortcut: Callable[[], bool] | None,
        target_duration_ticks: int | None,
    ) -> NativeApplyResult:
        t0 = time.perf_counter()

        index = get_prfpset_index(preferred_version=preferred_version)
        if index is None:
            return NativeApplyResult(ok=False, reason="prfpset_not_found", fallback_recommended=True)

        entry = index.lookup(preset_name, preset_category)
        if entry is None:
            return NativeApplyResult(ok=False, reason="preset_not_in_prfpset", fallback_recommended=True)

        synth = synthesize_trackitem_xml(
            by_id=index.by_id,
            filter_preset_ids=entry.filter_preset_ids,
            preset_name=entry.name,
            category=entry.category,
            target_duration_ticks=target_duration_ticks,
        )
        if synth is None:
            return NativeApplyResult(ok=False, reason="synthesis_failed", fallback_recommended=True)
        if synth.preset_types and synth.preset_types[0] == 2 and not target_duration_ticks and not synth.has_arb_params:
            # Anchor-to-Out-Point without opaque params is handled with exact per-clip duration in UXP.
            return NativeApplyResult(ok=False, reason="anchor_out_point_fallback", fallback_recommended=True)

        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(premiere_hwnd, ctypes.byref(pid))
        premiere_pid = int(pid.value)
        if not premiere_pid:
            return NativeApplyResult(ok=False, reason="invalid_premiere_pid", fallback_recommended=True)

        saved_clip_text = _read_clipboard_text()
        old_cursor = wintypes.POINT()
        _user32.GetCursorPos(ctypes.byref(old_cursor))

        has_any_video = synth.has_video_fx or synth.has_motion or synth.has_opacity or synth.has_time_remap
        passes: list[tuple[str, str, dict[str, bool], str, str, bool, int]] = []
        if has_any_video and synth.xml_text:
            passes.append((
                "video",
                synth.xml_text,
                {
                    "scale_times": synth.scale_times,
                    "motion": synth.has_motion,
                    "opacity": synth.has_opacity,
                    "time_remapping": synth.has_time_remap,
                    "unassigned_masks": False,
                },
                "video_effects",
                "video_effect_row0",
                synth.has_video_fx,
                synth.video_fx_count,
            ))
        if synth.has_audio_filters and synth.audio_xml_text:
            passes.append((
                "audio",
                synth.audio_xml_text,
                {
                    "scale_times": synth.scale_times,
                    "audio_volume": False,
                    "audio_channel_volume": False,
                    "audio_panner": False,
                    "audio_enhance": False,
                    "essential_sound": False,
                },
                "audio_effects",
                "audio_effect_row0",
                True,
                synth.audio_fx_count,
            ))

        if not passes:
            return NativeApplyResult(ok=False, reason="empty_preset", fallback_recommended=True)

        all_toggled: list[str] = []
        scale_final: str | None = None
        try:
            _user32.SetForegroundWindow(premiere_hwnd)
            time.sleep(0.045)

            def _trigger_paste_attributes() -> None:
                if paste_attributes_shortcut is not None:
                    paste_attributes_shortcut()
                else:
                    _send_vks(0x11, 0x12, 0x56)  # Ctrl+Alt+V

            def _wait_for_dialog(timeout_s: float) -> tuple[int, int] | None:
                deadline = time.perf_counter() + timeout_s
                while time.perf_counter() < deadline:
                    hit = _find_paste_attributes_dialog(premiere_pid)
                    if hit is not None:
                        return hit
                    time.sleep(0.015)
                return None

            for pass_idx, (pass_kind, pass_xml, desired, fx_parent, fx_row0, want_fx, fx_count) in enumerate(passes):
                if pass_idx > 0:
                    time.sleep(0.05)
                if not _write_clipboard_trackitem(pass_xml):
                    return NativeApplyResult(ok=False, reason="clipboard_write_failed", fallback_recommended=True)

                _trigger_paste_attributes()
                dialog = _wait_for_dialog(0.24)

                if dialog is None:
                    if focus_timeline_shortcut is not None:
                        focus_timeline_shortcut()
                    else:
                        _send_vks(0x10, 0x33)  # Shift+3 (Window > Timelines)
                    time.sleep(0.065)
                    _trigger_paste_attributes()
                    dialog = _wait_for_dialog(0.55)

                if dialog is None:
                    print(
                        f"[NativePreset] FAILED reason=paste_attributes_not_opened({pass_kind}) preset={preset_name!r}",
                        flush=True,
                    )
                    return NativeApplyResult(ok=False, reason="paste_attributes_not_opened", fallback_recommended=True)

                dlg_hwnd, view_hwnd = dialog

                # Wait for the dialog's first real painted frame (avoids reading transparent DWM fade-in).
                vr = wintypes.RECT()
                boxes: dict[str, dict] = {}
                paint_deadline = time.perf_counter() + 0.55
                while time.perf_counter() < paint_deadline:
                    if not _user32.IsWindowVisible(dlg_hwnd):
                        return NativeApplyResult(ok=False, reason="dialog_closed_early", fallback_recommended=True)
                    _user32.GetWindowRect(view_hwnd, ctypes.byref(vr))
                    if (vr.right - vr.left) >= 150 and (vr.bottom - vr.top) >= 300:
                        img = _grab_screen_rect(vr.left, vr.top, vr.right, vr.bottom)
                        cand = classify_paste_attributes_checkboxes(img)
                        if is_paste_attributes_painted(cand):
                            time.sleep(0.025)
                            img = _grab_screen_rect(vr.left, vr.top, vr.right, vr.bottom)
                            boxes = classify_paste_attributes_checkboxes(img)
                            break
                    time.sleep(0.015)

                if not boxes:
                    _send_vks(0x1B)  # Escape
                    print(f"[NativePreset] FAILED reason=dialog_paint_timeout preset={preset_name!r}", flush=True)
                    return NativeApplyResult(ok=False, reason="dialog_paint_timeout", fallback_recommended=True)

                # If we wanted audio/video effects and the target clip doesn't support that media type
                # (e.g. applying an audio preset to a video-only clip), bail cleanly instead of pasting nothing.
                if want_fx and (boxes.get(fx_parent) or {}).get("state") == "disabled":
                    _send_vks(0x1B)  # Escape
                    print(
                        f"[NativePreset] FAILED reason={fx_parent}_disabled preset={preset_name!r}",
                        flush=True,
                    )
                    return NativeApplyResult(ok=False, reason=f"{fx_parent}_disabled", fallback_recommended=True)

                # Sync top-level attribute checkboxes.
                for _pass in range(2):
                    changed = False
                    for key, want in desired.items():
                        box = boxes.get(key)
                        if not box or box["state"] == "disabled":
                            continue
                        need_click = (box["state"] != "checked") if want else (box["state"] != "unchecked")
                        if need_click:
                            _click_screen(vr.left + box["cx"], vr.top + box["cy"])
                            all_toggled.append(f"{key}:{box['state']}->{'checked' if want else 'unchecked'}")
                            changed = True
                    if not changed:
                        break
                    time.sleep(0.025)
                    img = _grab_screen_rect(vr.left, vr.top, vr.right, vr.bottom)
                    boxes = classify_paste_attributes_checkboxes(img)

                # Sync Effects parent + child list (with select_all reset for 2+ effects or unchecked row0).
                grp_box = boxes.get(fx_parent)
                if grp_box and grp_box["state"] != "disabled":
                    if not want_fx:
                        if grp_box["state"] != "unchecked":
                            _click_screen(vr.left + grp_box["cx"], vr.top + grp_box["cy"])
                            time.sleep(0.025)
                            img = _grab_screen_rect(vr.left, vr.top, vr.right, vr.bottom)
                            boxes = classify_paste_attributes_checkboxes(img)
                            all_toggled.append(f"{fx_parent}:{grp_box['state']}->unchecked")
                    else:
                        row0_state = (boxes.get(fx_row0) or {}).get("state")
                        need_select_all = (
                            fx_count >= 2
                            or grp_box["state"] != "checked"
                            or row0_state == "unchecked"
                        )
                        if need_select_all:
                            for _ in range(2):
                                if grp_box["state"] == "unchecked":
                                    break
                                _click_screen(vr.left + grp_box["cx"], vr.top + grp_box["cy"])
                                time.sleep(0.025)
                                img = _grab_screen_rect(vr.left, vr.top, vr.right, vr.bottom)
                                boxes = classify_paste_attributes_checkboxes(img)
                                grp_box = boxes.get(fx_parent) or grp_box
                            if grp_box["state"] == "unchecked":
                                _click_screen(vr.left + grp_box["cx"], vr.top + grp_box["cy"])
                                time.sleep(0.025)
                                img = _grab_screen_rect(vr.left, vr.top, vr.right, vr.bottom)
                                boxes = classify_paste_attributes_checkboxes(img)
                                all_toggled.append(f"{fx_parent}:select_all({fx_count})")

                scale_final = (boxes.get("scale_times") or {}).get("state")

                # Confirm OK via Enter; fallback to clicking OK button if Enter didn't dismiss.
                _send_vks(0x0D)
                closed = False
                close_deadline = time.perf_counter() + 0.30
                while time.perf_counter() < close_deadline:
                    if not _user32.IsWindowVisible(dlg_hwnd):
                        closed = True
                        break
                    time.sleep(0.015)

                if not closed and _user32.IsWindowVisible(dlg_hwnd):
                    ok_x = vr.left + int((vr.right - vr.left) * 0.70)
                    ok_y = vr.top + int((vr.bottom - vr.top) * 0.955)
                    _click_screen(ok_x, ok_y)
                    end_wait = time.perf_counter() + 0.55
                    while time.perf_counter() < end_wait:
                        if not _user32.IsWindowVisible(dlg_hwnd):
                            closed = True
                            break
                        time.sleep(0.015)

                if not closed and _user32.IsWindowVisible(dlg_hwnd):
                    _send_vks(0x1B)  # Escape so we never leave a stray dialog open
                    return NativeApplyResult(ok=False, reason="dialog_confirm_failed", fallback_recommended=True)

            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            print(
                f"[NativePreset] DONE preset={entry.name!r} filters={list(synth.filter_names)} "
                f"scale_times={synth.scale_times}({scale_final}) toggled={all_toggled} total_ms={elapsed_ms}",
                flush=True,
            )
            return NativeApplyResult(
                ok=True,
                reason="applied",
                fallback_recommended=False,
                toggled=tuple(all_toggled),
                apply_ms=elapsed_ms,
            )
        finally:
            _user32.SetCursorPos(old_cursor.x, old_cursor.y)
            if saved_clip_text is not None:
                time.sleep(0.04)
                _write_clipboard_text(saved_clip_text)
