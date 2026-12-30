"""Unit tests for companion.native_preset_apply (clipboard TrackItem + Paste Attributes engine)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from native_preset_apply import (
    NativePresetApplicator,
    PASTE_ATTR_CHECKBOX_SPECS,
    TICKS_PER_SECOND,
    _PrfpsetIndex,
    _get_audio_trackitem_template_xml,
    _get_trackitem_template_xml,
    classify_paste_attributes_checkboxes,
    is_paste_attributes_painted,
    synthesize_trackitem_xml,
)


_SAMPLE_PRFSET = """<?xml version="1.0" encoding="UTF-8"?>
<PremiereData Version="3">
  <BinTreeItem ObjectID="1">
    <TreeItemBase><Name>Presets</Name></TreeItemBase>
    <Items>
      <Item Index="0" ObjectRef="2"/>
      <Item Index="1" ObjectRef="3"/>
      <Item Index="2" ObjectRef="40"/>
    </Items>
  </BinTreeItem>
  <BinTreeItem ObjectID="2">
    <TreeItemBase><Name>Slides</Name></TreeItemBase>
    <Items>
      <Item Index="0" ObjectRef="10"/>
      <Item Index="1" ObjectRef="20"/>
    </Items>
  </BinTreeItem>
  <BinTreeItem ObjectID="3">
    <TreeItemBase><Name>Glows</Name></TreeItemBase>
    <Items>
      <Item Index="0" ObjectRef="30"/>
      <Item Index="1" ObjectRef="50"/>
      <Item Index="2" ObjectRef="60"/>
      <Item Index="3" ObjectRef="70"/>
    </Items>
  </BinTreeItem>

  <!-- Preset 1: Slide IN UP (Type=1 Anchor to In Point, Bezier keyframes, InstanceName) -->
  <TreeItem ObjectID="10">
    <TreeItemBase><Name>Slide IN UP</Name><Data ObjectRef="11"/></TreeItemBase>
  </TreeItem>
  <FilterPresetItem ObjectID="11">
    <FilterPresets><FilterPreset Index="0" ObjectRef="12"/></FilterPresets>
  </FilterPresetItem>
  <FilterPreset ObjectID="12">
    <Component ObjectRef="13"/>
    <FilterMatchName>AE.ADBE Geometry2</FilterMatchName>
    <Type>1</Type>
    <AnchorInPoint>0</AnchorInPoint>
    <AnchorOutPoint>254016000000</AnchorOutPoint>
  </FilterPreset>
  <VideoFilterComponent ObjectID="13" Version="9">
    <Component Version="7">
      <DisplayName>Transform</DisplayName>
      <InstanceName>Slide Up</InstanceName>
      <Params Version="1">
        <Param Index="0" ObjectRef="14"/>
      </Params>
    </Component>
    <MatchName>AE.ADBE Geometry2</MatchName>
  </VideoFilterComponent>
  <PointComponentParam ObjectID="14" Version="4">
    <Name>Position</Name>
    <IsTimeVarying>true</IsTimeVarying>
    <Keyframes>0,0.5:1.5,5,0,0,0.16,0,0.31,5,4,0,0,0,-0.17;215913600000,0.5:0.5,5,0,0,1,0,0.16,5,4,0,0.17,0,0;</Keyframes>
  </PointComponentParam>

  <!-- Preset 2: Duplicate name 'Slide IN UP' at top level -->
  <TreeItem ObjectID="40">
    <TreeItemBase><Name>Slide IN UP</Name><Data ObjectRef="41"/></TreeItemBase>
  </TreeItem>
  <FilterPresetItem ObjectID="41">
    <FilterPresets><FilterPreset Index="0" ObjectRef="42"/></FilterPresets>
  </FilterPresetItem>
  <FilterPreset ObjectID="42">
    <Component ObjectRef="43"/>
    <FilterMatchName>AE.ADBE Gaussian Blur 2</FilterMatchName>
    <Type>0</Type>
    <AnchorInPoint>0</AnchorInPoint>
    <AnchorOutPoint>508032000000</AnchorOutPoint>
  </FilterPreset>
  <VideoFilterComponent ObjectID="43" Version="9">
    <Component Version="7"><DisplayName>Gaussian Blur</DisplayName><Params Version="1"/></Component>
    <MatchName>AE.ADBE Gaussian Blur 2</MatchName>
  </VideoFilterComponent>

  <!-- Preset 3: Multi-effect + Motion intrinsic (Type=2 Anchor to Out Point) -->
  <TreeItem ObjectID="20">
    <TreeItemBase><Name>Out Zoom</Name><Data ObjectRef="21"/></TreeItemBase>
  </TreeItem>
  <FilterPresetItem ObjectID="21">
    <FilterPresets>
      <FilterPreset Index="0" ObjectRef="22"/>
      <FilterPreset Index="1" ObjectRef="25"/>
    </FilterPresets>
  </FilterPresetItem>
  <FilterPreset ObjectID="22">
    <Component ObjectRef="23"/>
    <FilterMatchName>AE.ADBE Motion</FilterMatchName>
    <Type>2</Type>
    <AnchorInPoint>0</AnchorInPoint>
    <AnchorOutPoint>762048000000</AnchorOutPoint>
  </FilterPreset>
  <VideoFilterComponent ObjectID="23" Version="9">
    <Component Version="7"><DisplayName>Motion</DisplayName><Intrinsic>true</Intrinsic><Params Version="1"/></Component>
    <MatchName>AE.ADBE Motion</MatchName>
  </VideoFilterComponent>
  <FilterPreset ObjectID="25">
    <Component ObjectRef="26"/>
    <FilterMatchName>AE.ADBE Gaussian Blur 2</FilterMatchName>
    <Type>2</Type>
    <AnchorInPoint>0</AnchorInPoint>
    <AnchorOutPoint>762048000000</AnchorOutPoint>
  </FilterPreset>
  <VideoFilterComponent ObjectID="26" Version="9">
    <Component Version="7"><DisplayName>Gaussian Blur</DisplayName><Params Version="1"/></Component>
    <MatchName>AE.ADBE Gaussian Blur 2</MatchName>
  </VideoFilterComponent>

  <!-- Preset 4: S_Glow with opaque ArbVideoComponentParam + PremiereFilterPrivateData (Type=0 Scale) -->
  <TreeItem ObjectID="30">
    <TreeItemBase><Name>S_Glow | In</Name><Data ObjectRef="31"/></TreeItemBase>
  </TreeItem>
  <FilterPresetItem ObjectID="31">
    <FilterPresets><FilterPreset Index="0" ObjectRef="32"/></FilterPresets>
  </FilterPresetItem>
  <FilterPreset ObjectID="32">
    <Component ObjectRef="33"/>
    <FilterMatchName>AE.S_Glow</FilterMatchName>
    <Type>0</Type>
    <AnchorInPoint>100000000000</AnchorInPoint>
    <AnchorOutPoint>608032000000</AnchorOutPoint>
  </FilterPreset>
  <VideoFilterComponent ObjectID="33" Version="9">
    <Component Version="7">
      <DisplayName>S_Glow</DisplayName>
      <Params Version="1"><Param Index="0" ObjectRef="34"/></Params>
    </Component>
    <PremiereFilterPrivateData Encoding="base64">AQA=</PremiereFilterPrivateData>
    <MatchName>AE.S_Glow</MatchName>
  </VideoFilterComponent>
  <ArbVideoComponentParam ObjectID="34" Version="4">
    <Name>mocha</Name>
    <StartKeyframeValue Encoding="base64">bW9jaGEtYmxvYg==</StartKeyframeValue>
  </ArbVideoComponentParam>

  <!-- Preset 5: Audio-only preset with mono + stereo variants (deduped to stereo) -->
  <TreeItem ObjectID="50">
    <TreeItemBase><Name>Echo Out</Name><Data ObjectRef="51"/></TreeItemBase>
  </TreeItem>
  <FilterPresetItem ObjectID="51">
    <FilterPresets>
      <FilterPreset Index="0" ObjectRef="52"/>
      <FilterPreset Index="1" ObjectRef="54"/>
    </FilterPresets>
  </FilterPresetItem>
  <FilterPreset ObjectID="52">
    <Component ObjectRef="53"/>
    <FilterMatchName>AudioEcho</FilterMatchName>
    <Type>1</Type>
  </FilterPreset>
  <AudioFilterComponent ObjectID="53" Version="4">
    <AudioComponent Version="3"><Component Version="7"><DisplayName>Delay</DisplayName></Component></AudioComponent>
    <OpaqueData Encoding="base64">bW9uby1kYXRh</OpaqueData>
    <FilterMatchName>AudioEcho</FilterMatchName>
    <ChannelConfigData>{"in":[{"layout":[100],"name":"","type":0}],"out":[{"layout":[100],"name":"","type":0}]}</ChannelConfigData>
  </AudioFilterComponent>
  <FilterPreset ObjectID="54">
    <Component ObjectRef="55"/>
    <FilterMatchName>AudioEcho</FilterMatchName>
    <Type>1</Type>
  </FilterPreset>
  <AudioFilterComponent ObjectID="55" Version="4">
    <AudioComponent Version="3"><Component Version="7"><DisplayName>Delay</DisplayName></Component></AudioComponent>
    <OpaqueData Encoding="base64">c3RlcmVvLWRhdGE=</OpaqueData>
    <FilterMatchName>AudioEcho</FilterMatchName>
    <ChannelConfigData>{"in":[{"layout":[100,101],"name":"","type":0}],"out":[{"layout":[100,101],"name":"","type":0}]}</ChannelConfigData>
  </AudioFilterComponent>

  <!-- Preset 6: Mixed video + audio preset -->
  <TreeItem ObjectID="60">
    <TreeItemBase><Name>AudioVideo Combo</Name><Data ObjectRef="61"/></TreeItemBase>
  </TreeItem>
  <FilterPresetItem ObjectID="61">
    <FilterPresets>
      <FilterPreset Index="0" ObjectRef="42"/>
      <FilterPreset Index="1" ObjectRef="52"/>
    </FilterPresets>
  </FilterPresetItem>

  <!-- Preset 7: 3-effect stack (2x Transform + Lumetri) + Time Remapping test -->
  <TreeItem ObjectID="70">
    <TreeItemBase><Name>Triple Stack</Name><Data ObjectRef="71"/></TreeItemBase>
  </TreeItem>
  <FilterPresetItem ObjectID="71">
    <FilterPresets>
      <FilterPreset Index="0" ObjectRef="12"/>
      <FilterPreset Index="1" ObjectRef="72"/>
      <FilterPreset Index="2" ObjectRef="74"/>
    </FilterPresets>
  </FilterPresetItem>
  <FilterPreset ObjectID="72">
    <Component ObjectRef="73"/>
    <FilterMatchName>AE.ADBE Lumetri</FilterMatchName>
    <Type>1</Type>
    <AnchorInPoint>0</AnchorInPoint>
    <AnchorOutPoint>254016000000</AnchorOutPoint>
  </FilterPreset>
  <VideoFilterComponent ObjectID="73" Version="9">
    <Component Version="7"><DisplayName>Lumetri Color</DisplayName><Params Version="1"/></Component>
    <MatchName>AE.ADBE Lumetri</MatchName>
  </VideoFilterComponent>
  <FilterPreset ObjectID="74">
    <Component ObjectRef="75"/>
    <FilterMatchName>AE.ADBE Time Remapping</FilterMatchName>
    <Type>1</Type>
    <AnchorInPoint>0</AnchorInPoint>
    <AnchorOutPoint>254016000000</AnchorOutPoint>
  </FilterPreset>
  <VideoFilterComponent ObjectID="75" Version="9">
    <Component Version="7"><DisplayName>Time Remapping</DisplayName><Intrinsic>true</Intrinsic><Params Version="1"/></Component>
    <MatchName>AE.ADBE Time Remapping</MatchName>
  </VideoFilterComponent>
</PremiereData>
"""


def _draw_synthetic_paste_attributes(
    states: dict[str, str],
    width: int = 386,
    height: int = 772,
    bg_rgb: tuple[int, int, int] = (29, 12, 19),
) -> Image.Image:
    """Render a synthetic OS_ViewContainer matching Premiere's Paste Attributes geometry."""
    img = Image.new("RGB", (width, height), bg_rgb)
    draw = ImageDraw.Draw(img)
    side = max(8, round(width * 0.031))
    half = side // 2
    for name, fx, fy in PASTE_ATTR_CHECKBOX_SPECS:
        st = states.get(name, "disabled")
        cx = int(round(width * fx))
        cy = int(round(height * fy))
        x0, y0 = cx - half, cy - half
        x1, y1 = x0 + side - 1, y0 + side - 1
        if st == "checked":
            draw.rectangle((x0, y0, x1, y1), fill=(210, 210, 215), outline=(220, 220, 225))
            # Small dark checkmark inside
            draw.line((x0 + 3, cy, cx, y1 - 3, x1 - 3, y0 + 3), fill=bg_rgb, width=1)
        elif st == "indeterminate":
            draw.rectangle((x0, y0, x1, y1), fill=bg_rgb, outline=(190, 190, 195))
            draw.line((x0 + 3, cy, x1 - 3, cy), fill=(210, 210, 215), width=1)
        elif st == "unchecked":
            draw.rectangle((x0, y0, x1, y1), fill=bg_rgb, outline=(190, 190, 195))
        else:  # disabled
            draw.rectangle((x0, y0, x1, y1), fill=bg_rgb, outline=(95, 92, 96))
    return img


class TestTrackItemTemplate(unittest.TestCase):
    def test_embedded_template_is_valid_and_anonymized(self):
        xml_text = _get_trackitem_template_xml()
        root = ET.fromstring(xml_text)
        self.assertEqual(root.tag, "PremiereData")
        for forbidden in ("Paulo", "Noki", "gato rindo", "comissions", "D:\\"):
            self.assertNotIn(forbidden.lower(), xml_text.lower())
        chain = next(
            el for el in root
            if el.tag == "VideoComponentChain" and el.attrib.get("ObjectID") == "66"
        )
        self.assertIsNone(chain.find("DefaultOpacity"))
        comps = chain.find("./ComponentChain/Components")
        self.assertIsNotNone(comps)
        self.assertEqual(len(list(comps)), 0)

    def test_embedded_audio_only_template_is_valid_and_anonymized(self):
        xml_text = _get_audio_trackitem_template_xml()
        root = ET.fromstring(xml_text)
        self.assertEqual(root.tag, "PremiereData")
        for forbidden in ("Paulo", "Noki", "vtuber", "Distortion", "comissions", "D:\\", "ESP.Tag", "VideoClipTrackItem"):
            self.assertNotIn(forbidden.lower(), xml_text.lower())
        achain = next(
            el for el in root
            if el.tag == "AudioComponentChain" and el.attrib.get("ObjectID") == "76"
        )
        self.assertEqual(len(list(achain.find("./ComponentChain/Components"))), 0)


class TestPrfpsetIndexAndSynthesis(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.prfpset_path = Path(self._tmp.name) / "Effect Presets and Custom Items.prfpset"
        self.prfpset_path.write_text(_SAMPLE_PRFSET, encoding="utf-8")
        st = self.prfpset_path.stat()
        self.index = _PrfpsetIndex(self.prfpset_path, st.st_mtime_ns, st.st_size)

    def tearDown(self):
        self._tmp.cleanup()

    def test_lookup_disambiguates_by_category(self):
        nested = self.index.lookup("Slide IN UP", "Slides")
        top = self.index.lookup("Slide IN UP", "")
        self.assertIsNotNone(nested)
        self.assertIsNotNone(top)
        self.assertEqual(nested.category, "Slides")
        self.assertEqual(top.category, "")
        self.assertNotEqual(nested.filter_preset_ids, top.filter_preset_ids)

    def test_synthesize_bezier_transform_preset(self):
        entry = self.index.lookup("Slide IN UP", "Slides")
        synth = synthesize_trackitem_xml(
            self.index.by_id,
            entry.filter_preset_ids,
            entry.name,
            entry.category,
        )
        self.assertIsNotNone(synth)
        self.assertFalse(synth.scale_times)
        self.assertFalse(synth.has_motion)
        self.assertFalse(synth.has_opacity)
        self.assertFalse(synth.has_time_remap)
        self.assertTrue(synth.has_video_fx)
        self.assertFalse(synth.has_audio_filters)
        self.assertFalse(synth.has_arb_params)
        self.assertEqual(synth.filter_names, ("Transform",))

        root = ET.fromstring(synth.xml_text)
        # Verify ObjectIDs are unique across entire XML document.
        oids = [el.attrib["ObjectID"] for el in root if "ObjectID" in el.attrib]
        self.assertEqual(len(oids), len(set(oids)))
        # Verify Bezier keyframes & InstanceName survived verbatim.
        self.assertIn("<InstanceName>Slide Up</InstanceName>", synth.xml_text)
        self.assertIn("215913600000,0.5:0.5,5,0,0,1,0,0.16,5,4,0,0.17,0,0;", synth.xml_text)

    def test_synthesize_opaque_arb_param_scale_preset(self):
        entry = self.index.lookup("S_Glow | In", "Glows")
        synth = synthesize_trackitem_xml(
            self.index.by_id,
            entry.filter_preset_ids,
            entry.name,
            entry.category,
        )
        self.assertIsNotNone(synth)
        self.assertTrue(synth.scale_times)
        self.assertTrue(synth.has_arb_params)
        self.assertTrue(synth.has_video_fx)
        self.assertIn("bW9jaGEtYmxvYg==", synth.xml_text)
        self.assertIn("<PremiereFilterPrivateData", synth.xml_text)
        root = ET.fromstring(synth.xml_text)
        vc = next(el for el in root if el.tag == "VideoClip" and el.attrib.get("ObjectID") == "72")
        self.assertEqual(vc.findtext("./Clip/InPoint"), "100000000000")
        self.assertEqual(vc.findtext("./Clip/OutPoint"), "608032000000")

    def test_synthesize_multi_filter_with_motion_and_anchor_out_shift(self):
        entry = self.index.lookup("Out Zoom", "Slides")
        target_dur = 2 * TICKS_PER_SECOND
        synth = synthesize_trackitem_xml(
            self.index.by_id,
            entry.filter_preset_ids,
            entry.name,
            entry.category,
            target_duration_ticks=target_dur,
        )
        self.assertIsNotNone(synth)
        self.assertTrue(synth.has_motion)
        self.assertTrue(synth.has_video_fx)
        self.assertEqual(synth.video_fx_count, 1)
        self.assertEqual(synth.filter_names, ("Motion", "Gaussian Blur"))
        root = ET.fromstring(synth.xml_text)
        vc = next(el for el in root if el.tag == "VideoClip" and el.attrib.get("ObjectID") == "72")
        # AnchorOutPoint = 3s (762048000000), target_dur = 2s -> InPoint shifted to 1s (254016000000)
        self.assertEqual(vc.findtext("./Clip/InPoint"), str(TICKS_PER_SECOND))
        self.assertEqual(vc.findtext("./Clip/OutPoint"), str(3 * TICKS_PER_SECOND))

    def test_audio_only_and_mixed_presets_synthesize_separate_video_and_audio_xmls(self):
        audio_only = self.index.lookup("Echo Out", "Glows")
        synth_a = synthesize_trackitem_xml(self.index.by_id, audio_only.filter_preset_ids, audio_only.name)
        self.assertIsNotNone(synth_a)
        self.assertTrue(synth_a.has_audio_filters)
        self.assertEqual(synth_a.audio_fx_count, 1)
        self.assertFalse(synth_a.has_video_fx)
        self.assertTrue(synth_a.has_arb_params)
        self.assertTrue(synth_a.audio_xml_text)
        self.assertNotIn("<VideoClipTrackItem", synth_a.audio_xml_text)
        # Deduped mono+stereo variants -> stereo OpaqueData preserved, mono skipped.
        self.assertIn("c3RlcmVvLWRhdGE=", synth_a.audio_xml_text)
        self.assertNotIn("bW9uby1kYXRh", synth_a.audio_xml_text)

        mixed = self.index.lookup("AudioVideo Combo", "Glows")
        synth_m = synthesize_trackitem_xml(self.index.by_id, mixed.filter_preset_ids, mixed.name)
        self.assertIsNotNone(synth_m)
        self.assertTrue(synth_m.has_audio_filters)
        self.assertEqual(synth_m.audio_fx_count, 1)
        self.assertTrue(synth_m.has_video_fx)
        self.assertEqual(synth_m.video_fx_count, 1)
        # Mixed presets emit a Video-only XML AND an Audio-only XML (2 sequential pastes).
        self.assertIn("<VideoClipTrackItem", synth_m.xml_text)
        self.assertNotIn("<AudioClipTrackItem", synth_m.xml_text)
        self.assertIn("<AudioClipTrackItem", synth_m.audio_xml_text)
        self.assertNotIn("<VideoClipTrackItem", synth_m.audio_xml_text)

    def test_multi_effect_stack_and_time_remapping_detection(self):
        entry = self.index.lookup("Triple Stack", "Glows")
        self.assertIsNotNone(entry)
        synth = synthesize_trackitem_xml(self.index.by_id, entry.filter_preset_ids, entry.name)
        self.assertIsNotNone(synth)
        self.assertEqual(synth.video_fx_count, 2)
        self.assertTrue(synth.has_video_fx)
        self.assertTrue(synth.has_time_remap)
        self.assertFalse(synth.has_motion)
        self.assertFalse(synth.has_opacity)
        self.assertEqual(synth.filter_names, ("Transform", "Lumetri Color", "Time Remapping"))
        # Every cloned component must have a unique <Component><ID>
        root = ET.fromstring(synth.xml_text)
        comp_ids = [
            el.findtext("./Component/ID")
            for el in root
            if el.tag == "VideoFilterComponent"
        ]
        self.assertEqual(len(comp_ids), 3)
        self.assertEqual(len(set(comp_ids)), 3)

        # Matches real Premiere Pro 27 clipboard XML: intrinsic first, then standard video FX
        # bottom-to-top in VideoComponentChain + ObjectID/doc order, with Component/ID assigned
        # top-to-bottom (lowest ID = top effect in Effect Controls).
        by_oid = {el.attrib["ObjectID"]: el for el in root if "ObjectID" in el.attrib}
        chain = by_oid["66"]
        chain_match_names = [
            by_oid[c.attrib["ObjectRef"]].findtext("MatchName")
            for c in chain.findall("./ComponentChain/Components/Component")
        ]
        self.assertEqual(
            chain_match_names,
            ["AE.ADBE Time Remapping", "AE.ADBE Lumetri", "AE.ADBE Geometry2"],
        )

    def test_video_fx_chain_matches_premiere_27_order_and_ids(self):
        # Regression (verified against real Premiere Pro 27 Ctrl+C clipboard XML):
        # VideoComponentChain & ObjectID/doc order store FX bottom-to-top (Mirror 2, Mirror 1, Transform),
        # while Component/ID counts top-to-bottom (Transform lowest ID, Mirror 2 highest ID).
        prfpset = """<?xml version="1.0" encoding="UTF-8"?>
<PremiereData Version="3">
  <BinTreeItem ObjectID="1">
    <TreeItemBase><Name>Presets</Name></TreeItemBase>
    <Items><Item Index="0" ObjectRef="10"/></Items>
  </BinTreeItem>
  <TreeItem ObjectID="10">
    <TreeItemBase><Name>1. Main Preset</Name><Data ObjectRef="11"/></TreeItemBase>
  </TreeItem>
  <FilterPresetItem ObjectID="11">
    <FilterPresets>
      <FilterPreset Index="0" ObjectRef="12"/>
      <FilterPreset Index="1" ObjectRef="14"/>
      <FilterPreset Index="2" ObjectRef="16"/>
    </FilterPresets>
  </FilterPresetItem>
  <FilterPreset ObjectID="12"><Component ObjectRef="13"/><FilterMatchName>AE.ADBE Geometry2</FilterMatchName><Type>0</Type><AnchorInPoint>1000</AnchorInPoint><AnchorOutPoint>34868800000</AnchorOutPoint></FilterPreset>
  <VideoFilterComponent ObjectID="13" Version="9"><Component Version="7"><DisplayName>Transform</DisplayName><Params Version="1"/></Component><MatchName>AE.ADBE Geometry2</MatchName></VideoFilterComponent>
  <FilterPreset ObjectID="14"><Component ObjectRef="15"/><FilterMatchName>AE.ADBE Mirror</FilterMatchName><Type>0</Type><AnchorInPoint>1000</AnchorInPoint><AnchorOutPoint>34868800000</AnchorOutPoint></FilterPreset>
  <VideoFilterComponent ObjectID="15" Version="9"><Component Version="7"><DisplayName>Mirror</DisplayName><InstanceName>Mirror 1</InstanceName><Params Version="1"/></Component><MatchName>AE.ADBE Mirror</MatchName></VideoFilterComponent>
  <FilterPreset ObjectID="16"><Component ObjectRef="17"/><FilterMatchName>AE.ADBE Mirror</FilterMatchName><Type>0</Type><AnchorInPoint>1000</AnchorInPoint><AnchorOutPoint>34868800000</AnchorOutPoint></FilterPreset>
  <VideoFilterComponent ObjectID="17" Version="9"><Component Version="7"><DisplayName>Mirror</DisplayName><InstanceName>Mirror 2</InstanceName><Params Version="1"/></Component><MatchName>AE.ADBE Mirror</MatchName></VideoFilterComponent>
</PremiereData>
"""
        path = Path(self._tmp.name) / "order_test.prfpset"
        path.write_text(prfpset, encoding="utf-8")
        st = path.stat()
        idx = _PrfpsetIndex(path, st.st_mtime_ns, st.st_size)
        entry = idx.lookup("1. Main Preset")
        self.assertIsNotNone(entry)
        synth = synthesize_trackitem_xml(idx.by_id, entry.filter_preset_ids, entry.name)
        self.assertIsNotNone(synth)
        self.assertEqual(synth.filter_names, ("Transform", "Mirror", "Mirror"))
        root = ET.fromstring(synth.xml_text)
        by_oid = {el.attrib["ObjectID"]: el for el in root if "ObjectID" in el.attrib}
        chain = by_oid["66"]
        chain_labels = [
            by_oid[c.attrib["ObjectRef"]].findtext("./Component/InstanceName")
            or by_oid[c.attrib["ObjectRef"]].findtext("./Component/DisplayName")
            for c in chain.findall("./ComponentChain/Components/Component")
        ]
        chain_ids = [
            int(by_oid[c.attrib["ObjectRef"]].findtext("./Component/ID"))
            for c in chain.findall("./ComponentChain/Components/Component")
        ]
        self.assertEqual(chain_labels, ["Mirror 2", "Mirror 1", "Transform"])
        self.assertEqual(chain_ids, [12, 11, 10])
        # Document order and ObjectID ascending also match bottom-to-top
        doc_labels = [
            el.findtext("./Component/InstanceName") or el.findtext("./Component/DisplayName")
            for el in root if el.tag == "VideoFilterComponent"
        ]
        self.assertEqual(doc_labels, ["Mirror 2", "Mirror 1", "Transform"])
        # Short presets (< 1s) must preserve their real duration rather than clamping to 1s.
        ti = by_oid["62"].find("./ClipTrackItem/TrackItem")
        self.assertEqual(ti.findtext("End"), "34868799000")

    def test_subcomponent_mask_gets_unique_component_id(self):
        prfpset = """<?xml version="1.0" encoding="UTF-8"?>
<PremiereData Version="3">
  <BinTreeItem ObjectID="1">
    <TreeItemBase><Name>Presets</Name></TreeItemBase>
    <Items><Item Index="0" ObjectRef="10"/></Items>
  </BinTreeItem>
  <TreeItem ObjectID="10">
    <TreeItemBase><Name>Masked Tint</Name><Data ObjectRef="11"/></TreeItemBase>
  </TreeItem>
  <FilterPresetItem ObjectID="11">
    <FilterPresets>
      <FilterPreset Index="0" ObjectRef="12"/>
    </FilterPresets>
  </FilterPresetItem>
  <FilterPreset ObjectID="12"><Component ObjectRef="13"/><FilterMatchName>AE.ADBE Tint</FilterMatchName><Type>1</Type><AnchorInPoint>0</AnchorInPoint><AnchorOutPoint>254016000000</AnchorOutPoint></FilterPreset>
  <VideoFilterComponent ObjectID="13" Version="9">
    <Component Version="7"><DisplayName>Tint</DisplayName><Params Version="1"/></Component>
    <MatchName>AE.ADBE Tint</MatchName>
    <SubComponents Version="1"><SubComponent Index="0" ObjectRef="14"/></SubComponents>
  </VideoFilterComponent>
  <VideoFilterComponent ObjectID="14" Version="9">
    <Component Version="7"><DisplayName>Mask2</DisplayName><InstanceName>1</InstanceName><Params Version="1"/></Component>
    <MatchName>AE.ADBE AEMask2</MatchName>
  </VideoFilterComponent>
</PremiereData>
"""
        path = Path(self._tmp.name) / "mask_test.prfpset"
        path.write_text(prfpset, encoding="utf-8")
        st = path.stat()
        idx = _PrfpsetIndex(path, st.st_mtime_ns, st.st_size)
        entry = idx.lookup("Masked Tint")
        self.assertIsNotNone(entry)
        synth = synthesize_trackitem_xml(idx.by_id, entry.filter_preset_ids, entry.name)
        self.assertIsNotNone(synth)
        root = ET.fromstring(synth.xml_text)
        by_oid = {el.attrib["ObjectID"]: el for el in root if "ObjectID" in el.attrib}
        tint = next(el for el in root if el.tag == "VideoFilterComponent" and el.findtext("MatchName") == "AE.ADBE Tint")
        sub_oid = tint.find("./SubComponents/SubComponent").attrib["ObjectRef"]
        mask = by_oid[sub_oid]
        tint_id = tint.findtext("./Component/ID")
        mask_id = mask.findtext("./Component/ID")
        self.assertTrue(tint_id and mask_id)
        self.assertNotEqual(tint_id, mask_id)


class TestPasteAttributesCheckboxClassifier(unittest.TestCase):
    def test_classifies_all_states_across_dpi_scales(self):
        expected = {
            "scale_times": "unchecked",
            "motion": "checked",
            "vector_motion": "disabled",
            "opacity": "checked",
            "time_remapping": "checked",
            "unassigned_masks": "unchecked",
            "video_effects": "checked",
            "video_effect_row0": "checked",
            "audio_volume": "disabled",
            "audio_channel_volume": "disabled",
            "audio_panner": "disabled",
            "audio_enhance": "disabled",
            "audio_effects": "disabled",
        }
        for width, height in ((257, 515), (386, 772), (514, 1030)):
            img = _draw_synthetic_paste_attributes(expected, width=width, height=height)
            boxes = classify_paste_attributes_checkboxes(img)
            self.assertTrue(is_paste_attributes_painted(boxes))
            for key, want_state in expected.items():
                self.assertEqual(
                    boxes[key]["state"],
                    want_state,
                    f"Mismatch at {width}x{height} for {key}: {boxes[key]}",
                )

    def test_unpainted_flat_surface_is_rejected(self):
        # Regression: premature BitBlt during DWM fade-in produced a uniform gray frame.
        flat_img = Image.new("RGB", (386, 772), (140, 140, 140))
        boxes = classify_paste_attributes_checkboxes(flat_img)
        self.assertFalse(is_paste_attributes_painted(boxes))

    def test_half_opacity_dwm_fade_in_is_rejected(self):
        # Regression: 50% DWM fade-in caused checked Scale Attribute Times to read as dim/indeterminate.
        full = _draw_synthetic_paste_attributes(
            {
                "scale_times": "checked",
                "motion": "unchecked",
                "opacity": "unchecked",
                "time_remapping": "unchecked",
                "video_effects": "checked",
            }
        )
        half = Image.blend(Image.new("RGB", full.size, (35, 35, 35)), full, 0.5)
        self.assertTrue(is_paste_attributes_painted(classify_paste_attributes_checkboxes(full)))
        self.assertFalse(is_paste_attributes_painted(classify_paste_attributes_checkboxes(half)))

    def test_indeterminate_checkbox_detected(self):
        states = {
            "scale_times": "unchecked",
            "motion": "unchecked",
            "video_effects": "indeterminate",
        }
        img = _draw_synthetic_paste_attributes(states)
        boxes = classify_paste_attributes_checkboxes(img)
        self.assertTrue(is_paste_attributes_painted(boxes))
        self.assertEqual(boxes["video_effects"]["state"], "indeterminate")


class TestNativePresetApplicatorGuards(unittest.TestCase):
    def test_zero_selected_clips_returns_no_fallback(self):
        app = NativePresetApplicator()
        res = app.apply_preset(premiere_hwnd=12345, preset_name="Slide IN UP", selected_clip_count=0)
        self.assertFalse(res.ok)
        self.assertEqual(res.reason, "no_selected_clips")
        self.assertFalse(res.fallback_recommended)

    def test_missing_hwnd_recommends_fallback(self):
        app = NativePresetApplicator()
        res = app.apply_preset(premiere_hwnd=0, preset_name="Slide IN UP", selected_clip_count=1)
        self.assertFalse(res.ok)
        self.assertEqual(res.reason, "no_premiere_hwnd")
        self.assertTrue(res.fallback_recommended)


if __name__ == "__main__":
    unittest.main()
