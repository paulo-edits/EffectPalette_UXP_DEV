"use strict";

// With reconstructEasing on, a preset's animated parameters are rebuilt as one keyframe per frame.
// The value at every frame comes from the preset's own speed/influence/tangent fields. These pin
// the exact values produced for a point (curved path) and a scalar parameter, so that changing how
// they are computed -- for speed, not for a different result -- is caught if a single value moves.
//
// Off-host: proves the arithmetic of the handler, not how the host treats the keyframes written.

const assert = require("assert");
const { makeWorld, loadHandlers, restoreModuleLoad, movingPresetXml } = require("./fake-host.js");

async function run() {
  const world = makeWorld();
  world.presetXml = movingPresetXml(1);
  const handlers = loadHandlers(world);
  await handlers["catalog.effectPresets.readFromPath"]({ payload: { path: "C:/x/p.prfpset" } });
  await handlers["timeline.applyImportedEffectPreset"]({
    payload: { name: "Moving", category: "", reconstructEasing: true }
  });

  const round = (value) => Math.round(value * 1e9) / 1e9;
  const position = (world.keyframes[0] || []).map((kf) => [round(kf.position.seconds), round(kf.value.x), round(kf.value.y)]);
  const scale = (world.keyframes[1] || []).map((kf) => [round(kf.position.seconds), round(kf.value)]);

  assert.strictEqual(position.length, 31, "one keyframe per frame over 1 s at 30 fps, both ends included");
  assert.strictEqual(scale.length, 31);
  const actual = { position, scale };
  if (process.env.PRINT_GOLDEN) { console.log(JSON.stringify(actual)); return; }
  assert.deepStrictEqual(actual, require("./easing-sampling.golden.json"));
  console.log("Easing sampling tests passed.");
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

process.on("exit", restoreModuleLoad);
