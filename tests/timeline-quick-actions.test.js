"use strict";

// Off-host tests for Phase B timeline quick actions:
// - timeline.removeEffects (all/video/audio, byName, preserves intrinsic fixed components, single undo transaction)
// - timeline.setIntrinsicParam (opacity, scale, rotation, reset_motion, reset_opacity)

const assert = require("assert");
const { makeWorld, loadHandlers, restoreModuleLoad } = require("./fake-host.js");

function makeEffectComponent(matchName, displayName) {
  return {
    matchName,
    async getMatchName() { return matchName; },
    async getDisplayName() { return displayName; }
  };
}

function makeIntrinsicComponent(matchName, paramNames) {
  const written = {};
  const params = paramNames.map((name, idx) => ({
    displayName: name,
    async createKeyframe(value) { return { value }; },
    createSetValueAction(keyframe) {
      return {
        apply() { written[name] = keyframe.value; }
      };
    }
  }));
  return {
    matchName,
    written,
    async getMatchName() { return matchName; },
    async getDisplayName() { return matchName; },
    async getParamCount() { return params.length; },
    async getParam(i) { return params[i]; }
  };
}

async function testRemoveEffectsPreservesIntrinsicAndSupportsNameFilter() {
  const world = makeWorld();
  const blur = makeEffectComponent("AE.ADBE Gaussian Blur 2", "Gaussian Blur");
  const glow = makeEffectComponent("AE.S_Glow", "S_Glow");
  world.chain.components.push(blur, glow);
  const handlers = loadHandlers(world);

  // Remove only Gaussian Blur by name.
  const named = await handlers["timeline.removeEffects"]({
    payload: { scope: "all", effectName: "Gaussian" }
  });
  assert.strictEqual(named.removedCount, 1);
  assert.deepStrictEqual(named.removedNames, ["Gaussian Blur"]);
  assert.strictEqual(world.chain.components.length, 3, "intrinsic Opacity + Motion + S_Glow remain");

  // Remove all remaining non-intrinsic effects.
  const all = await handlers["timeline.removeEffects"]({
    payload: { scope: "video" }
  });
  assert.strictEqual(all.removedCount, 1);
  assert.deepStrictEqual(all.removedNames, ["S_Glow"]);
  assert.strictEqual(world.chain.components.length, 2, "only intrinsic Opacity and Motion remain");

  // Running again with only intrinsic components fails clearly.
  await assert.rejects(
    handlers["timeline.removeEffects"]({ payload: { scope: "all" } }),
    /No removable effects/i
  );
}

async function testSetIntrinsicParams() {
  const world = makeWorld();
  const opacity = makeIntrinsicComponent("AE.ADBE Opacity", ["Opacity"]);
  const motion = makeIntrinsicComponent("AE.ADBE Motion", [
    "Position", "Scale", "Scale Width", "Uniform Scale", "Rotation", "Anchor Point"
  ]);
  world.chain.components = [opacity, motion];
  const handlers = loadHandlers(world);

  const opRes = await handlers["timeline.setIntrinsicParam"]({
    payload: { param: "opacity", value: 50 }
  });
  assert.strictEqual(opRes.affectedClipCount, 1);
  assert.strictEqual(opacity.written.Opacity, 50);

  await handlers["timeline.setIntrinsicParam"]({
    payload: { param: "scale", value: 125 }
  });
  assert.strictEqual(motion.written.Scale, 125);

  await handlers["timeline.setIntrinsicParam"]({
    payload: { param: "rotation", value: 90 }
  });
  assert.strictEqual(motion.written.Rotation, 90);

  await handlers["timeline.setIntrinsicParam"]({
    payload: { param: "reset_motion" }
  });
  assert.strictEqual(motion.written.Scale, 100);
  assert.strictEqual(motion.written.Rotation, 0);

  await handlers["timeline.setIntrinsicParam"]({
    payload: { param: "reset_opacity" }
  });
  assert.strictEqual(opacity.written.Opacity, 100);
}

async function run() {
  await testRemoveEffectsPreservesIntrinsicAndSupportsNameFilter();
  await testSetIntrinsicParams();
  console.log("Timeline quick action tests passed.");
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

process.on("exit", restoreModuleLoad);
