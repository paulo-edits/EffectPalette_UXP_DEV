"use strict";

// A preset rebuilt with reconstructEasing writes one keyframe per frame, about a millisecond each
// in the host. A preset animated over minutes (a 12 minute shake) would need tens of thousands
// per parameter and outlast the companion's 30 s deadline. Past a budget the plugin samples
// fewer frames -- always keeping the first, the last and the frame nearest each of the preset's
// own keyframes -- and every sample it does take is still exactly on the dense curve.
//
// Off-host: proves which frames are sampled and what they hold, not what the host does with them.

const assert = require("assert");
const { makeWorld, loadHandlers, restoreModuleLoad, movingPresetXml, TICKS } = require("./fake-host.js");

async function apply(seconds, extraPayload, clipSeconds) {
  const world = makeWorld();
  world.presetXml = movingPresetXml(seconds);
  world.clipSeconds = clipSeconds || seconds + 10;
  const handlers = loadHandlers(world);
  await handlers["catalog.effectPresets.readFromPath"]({ payload: { path: "C:/x/p.prfpset" } });
  const result = await handlers["timeline.applyImportedEffectPreset"]({
    payload: Object.assign({ name: "Moving", category: "", reconstructEasing: true }, extraPayload)
  });
  return { world, result };
}

const pairs = (keyframes, valueOf) => keyframes.map((kf) => `${kf.position.seconds.toFixed(9)}|${valueOf(kf)}`);
const pointValue = (kf) => `${kf.value.x.toFixed(9)},${kf.value.y.toFixed(9)}`;
const scalarValue = (kf) => kf.value.toFixed(9);

async function run() {
  // 1. Under the budget nothing changes: one keyframe per frame, both ends included.
  {
    const { world, result } = await apply(1, {});
    assert.strictEqual(world.keyframes[0].length, 31);
    assert.strictEqual(world.keyframes[1].length, 31);
    assert.strictEqual(result.samplingReduced, false);
  }

  // 2. Over the budget: far fewer keyframes, same curve.
  {
    const dense = await apply(1, { maxKeyframes: 1000000 });
    const capped = await apply(1, { maxKeyframes: 20 });   // 10 per animated parameter
    assert.strictEqual(capped.result.samplingReduced, true);
    for (const [index, valueOf] of [[0, pointValue], [1, scalarValue]]) {
      const keys = capped.world.keyframes[index];
      assert.ok(keys.length >= 2 && keys.length <= 12, `parameter ${index}: ${keys.length} keyframes`);
      assert.strictEqual(keys[0].position.seconds, 0, "the first frame is kept");
      assert.ok(Math.abs(keys[keys.length - 1].position.seconds - 1) < 1e-9, "the last frame is kept");
      const denseSet = new Set(pairs(dense.world.keyframes[index], valueOf));
      pairs(keys, valueOf).forEach((pair) => assert.ok(denseSet.has(pair), `sample ${pair} is not on the dense curve`));
    }
  }

  // 3. A preset animated over ten minutes stays inside the default budget.
  {
    const { world, result } = await apply(600, {}, 700);   // 18001 frames per parameter at 30 fps
    const total = world.keyframes[0].length + world.keyframes[1].length;
    assert.ok(total <= 12000 + 4, `${total} keyframes written`);
    assert.ok(world.keyframes[0].length > 100, "still a usable curve");
    assert.ok(Math.abs(world.keyframes[0][world.keyframes[0].length - 1].position.seconds - 600) < 1e-6);
    assert.strictEqual(result.samplingReduced, true);
    assert.ok(result.perClip[0].animatedParameters.every((entry) => entry.sampleStepFrames > 1));
  }

  // 4. A clip shorter than the animation takes the part that fits, cut at the clip's last frame.
  {
    const { world, result } = await apply(10, {}, 2);   // 10 s of animation on a 2 s clip
    assert.strictEqual(result.animationCutAtClipEnd, true);
    for (const index of [0, 1]) {
      const keys = world.keyframes[index];
      assert.strictEqual(keys.length, 61, `parameter ${index}: one keyframe per frame over the 2 s that fit`);
      assert.strictEqual(keys[0].position.seconds, 0);
      assert.ok(Math.abs(keys[keys.length - 1].position.seconds - 2) < 1e-9, "the last keyframe is at the clip's end");
      assert.ok(keys.every((kf) => kf.position.seconds <= 2 + 1e-9), "nothing past the end of the clip");
    }
  }

  // 5. A clip that is long enough is not reported as cut.
  {
    const { result } = await apply(1, {}, 5);
    assert.strictEqual(result.animationCutAtClipEnd, false);
  }

  // 6. Anchor to Out Point (Type=2): keyframes in the last 0.6 s of a 5 s source clip land at
  //    the end of a 3 s target clip (2.4 s .. 3.0 s) with animationCutAtClipEnd=false.
  {
    const makeTypedPresetXml = (typeCode, anchorInSec, anchorOutSec, k0Sec, k1Sec) => `<Root>
      <BinTreeItem ObjectID="1"><TreeItemBase><Name>Presets</Name></TreeItemBase>
        <Items><Item Index="0" ObjectRef="10"/></Items></BinTreeItem>
      <TreeItem ObjectID="10"><TreeItemBase><Name>Typed</Name><Data ObjectRef="11"/></TreeItemBase></TreeItem>
      <FilterPresetItem ObjectID="11"><FilterPresets><FilterPreset Index="0" ObjectRef="12"/></FilterPresets></FilterPresetItem>
      <FilterPreset ObjectID="12"><Component ObjectRef="13"/><MediaType>video</MediaType>
        <Type>${typeCode}</Type>
        <FilterMatchName>AE.ADBE Geometry2</FilterMatchName>
        <AnchorInPoint>${Math.round(anchorInSec * TICKS)}</AnchorInPoint>
        <AnchorOutPoint>${Math.round(anchorOutSec * TICKS)}</AnchorOutPoint></FilterPreset>
      <VideoFilterComponent ObjectID="13"><Component><DisplayName>Transform</DisplayName>
        <Params><Param Index="0" ObjectRef="14"/></Params></Component></VideoFilterComponent>
      <VideoComponentParam ObjectID="14"><Name>Scale</Name><ParameterControlType>8</ParameterControlType>
        <Keyframes>${Math.round(k0Sec * TICKS)},100,0,0,0,0.33,0,0.33;${Math.round(k1Sec * TICKS)},150,0,0,0,0.33,0,0.33</Keyframes>
        <ParameterID>2</ParameterID><IsTimeVarying>true</IsTimeVarying><StartKeyframe>0,100,0,0,0,0,0,0</StartKeyframe></VideoComponentParam>
    </Root>`;

    // 6a. Type=2 on a 3 s clip (both reconstructEasing=true and false).
    for (const reconstructEasing of [true, false]) {
      const world = makeWorld();
      world.presetXml = makeTypedPresetXml(2, 10, 15, 14.4, 15.0);
      world.clipSeconds = 3.0;
      const handlers = loadHandlers(world);
      await handlers["catalog.effectPresets.readFromPath"]({ payload: { path: "C:/x/p.prfpset" } });
      const result = await handlers["timeline.applyImportedEffectPreset"]({
        payload: { name: "Typed", category: "", reconstructEasing }
      });
      assert.strictEqual(result.animationCutAtClipEnd, false);
      const keys = world.keyframes[0];
      assert.ok(keys && keys.length >= 2);
      assert.ok(Math.abs(keys[0].position.seconds - 2.4) < 1e-6, `start=${keys[0].position.seconds}`);
      assert.ok(Math.abs(keys[keys.length - 1].position.seconds - 3.0) < 1e-6, `end=${keys[keys.length - 1].position.seconds}`);
    }

    // 6b. Type=2 on a clip shorter than the 0.6 s animation (0.3 s clip) trims the leading edge cleanly.
    {
      const world = makeWorld();
      world.presetXml = makeTypedPresetXml(2, 10, 15, 14.4, 15.0);
      world.clipSeconds = 0.3;
      const handlers = loadHandlers(world);
      await handlers["catalog.effectPresets.readFromPath"]({ payload: { path: "C:/x/p.prfpset" } });
      const result = await handlers["timeline.applyImportedEffectPreset"]({
        payload: { name: "Typed", category: "", reconstructEasing: true }
      });
      assert.strictEqual(result.animationCutAtClipEnd, true);
      const keys = world.keyframes[0];
      assert.ok(keys && keys.length >= 2);
      assert.ok(Math.abs(keys[0].position.seconds - 0.0) < 1e-6);
      assert.ok(Math.abs(keys[keys.length - 1].position.seconds - 0.3) < 1e-6);
    }

    // 7. Scale (Type=0): 5 s source span scaled onto a 2.5 s target clip halves keyframe positions.
    {
      const world = makeWorld();
      world.presetXml = makeTypedPresetXml(0, 10, 15, 10, 15);
      world.clipSeconds = 2.5;
      const handlers = loadHandlers(world);
      await handlers["catalog.effectPresets.readFromPath"]({ payload: { path: "C:/x/p.prfpset" } });
      const result = await handlers["timeline.applyImportedEffectPreset"]({
        payload: { name: "Typed", category: "", reconstructEasing: true }
      });
      assert.strictEqual(result.animationCutAtClipEnd, false);
      const keys = world.keyframes[0];
      assert.ok(keys && keys.length >= 2);
      assert.ok(Math.abs(keys[0].position.seconds - 0.0) < 1e-6);
      assert.ok(Math.abs(keys[keys.length - 1].position.seconds - 2.5) < 1e-6);
    }
  }

  console.log("Keyframe budget tests passed.");
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

process.on("exit", restoreModuleLoad);
