"use strict";

// Where a new effect lands in a clip's chain, and what state its parameters start in. Both were
// probed on the real host against Premiere's own manual application (double-clicking in the
// Effects panel), and the plugin differed in two ways:
//
//  - VIDEO: Premiere shows the standard effects of a clip in the reverse of chain order, and puts a
//    new one at the first slot after the fixed effects (Opacity, Motion), so applying Blur and then
//    Tint leaves the chain Opacity, Motion, Tint, Blur and the panel shows Blur above Tint. The plugin
//    appended at the end, which put Tint above Blur.
//  - AUDIO: an effect created through AudioFilterFactory comes with every parameter keyframe-enabled
//    (46 of 46 on the Parametric Equalizer), where applying it by hand leaves none, so scrubbing
//    while adjusting it kept creating keyframes. Audio effects do go at the end of the chain.
//
// Off-host: proves what the handlers ask for, against a host modelled on those probes.

const assert = require("assert");
const { makeWorld, loadHandlers, restoreModuleLoad } = require("./fake-host.js");

const matchNames = (world) => world.chain.components.map((component) => component.matchName);

async function run() {
  // 1. Video: the second effect goes below the first, as it does when applied by hand.
  {
    const world = makeWorld();
    const handlers = loadHandlers(world);
    const first = await handlers["timeline.applyVideoEffect"]({ payload: { matchName: "AE.ADBE Gaussian Blur 2" } });
    const second = await handlers["timeline.applyVideoEffect"]({ payload: { matchName: "AE.ADBE Tint" } });
    assert.deepStrictEqual(matchNames(world), [
      "AE.ADBE Opacity", "AE.ADBE Motion", "AE.ADBE Tint", "AE.ADBE Gaussian Blur 2"
    ]);
    assert.strictEqual(first.verificationSucceeded, true);
    assert.strictEqual(second.verificationSucceeded, true, "the check looks where the effect really went");
    assert.strictEqual(world.transactions.length, 2, "one undo step per effect");
  }

  // 2. Video: the first effect on a clip lands right after the fixed ones.
  {
    const world = makeWorld();
    const handlers = loadHandlers(world);
    await handlers["timeline.applyVideoEffect"]({ payload: { matchName: "AE.ADBE Tint" } });
    assert.deepStrictEqual(matchNames(world), ["AE.ADBE Opacity", "AE.ADBE Motion", "AE.ADBE Tint"]);
  }

  // 2b. A text/shape clip: Opacity, Motion, Graphic Group, then its content. The effect goes between the
  // group and the content (probed: applied by hand, Blur lands there), above the content in the panel.
  {
    const world = makeWorld();
    world.chain.components.push(
      { matchName: "AE.ADBE Graphic Group", async getMatchName() { return "AE.ADBE Graphic Group"; } },
      { matchName: "AE.ADBE Text", async getMatchName() { return "AE.ADBE Text"; } }
    );
    const handlers = loadHandlers(world);
    const first = await handlers["timeline.applyVideoEffect"]({ payload: { matchName: "AE.ADBE Gaussian Blur 2" } });
    await handlers["timeline.applyVideoEffect"]({ payload: { matchName: "AE.ADBE Tint" } });
    assert.deepStrictEqual(matchNames(world), [
      "AE.ADBE Opacity", "AE.ADBE Motion", "AE.ADBE Graphic Group",
      "AE.ADBE Tint", "AE.ADBE Gaussian Blur 2", "AE.ADBE Text"
    ]);
    assert.strictEqual(first.verificationSucceeded, true);
  }

  // 3. Audio: appended at the end, in application order, and no parameter left keyframe-enabled.
  {
    const world = makeWorld();
    world.audioClip = true;
    const handlers = loadHandlers(world);
    const first = await handlers["timeline.applyAudioEffect"]({ payload: { displayName: "Bass" } });
    await handlers["timeline.applyAudioEffect"]({ payload: { displayName: "Treble" } });
    assert.deepStrictEqual(matchNames(world).slice(2), ["audio:Bass", "audio:Treble"]);
    for (const component of world.chain.components.slice(2)) {
      for (let index = 0; index < 4; index += 1) {
        assert.strictEqual((await component.getParam(index)).varying, false, `${component.matchName} param ${index}`);
      }
    }
    assert.strictEqual(first.verificationSucceeded, true);
    assert.strictEqual(first.keyframingTurnedOff, 4, "all four parameters were switched off");
    assert.strictEqual(first.keyframingLeftOn, 0);
    assert.strictEqual(world.transactions.length, 4, "insertion, then the keyframing, for each of the two effects");
  }

  // 4. If turning the keyframing off is refused the effect is still applied, and the result says so.
  {
    const world = makeWorld();
    world.audioClip = true;
    world.rejectTransaction = (name) => /keyframing/i.test(name);
    const handlers = loadHandlers(world);
    const result = await handlers["timeline.applyAudioEffect"]({ payload: { displayName: "Bass" } });
    assert.strictEqual(matchNames(world).slice(2).length, 1, "the effect is on the clip");
    assert.strictEqual(result.verificationSucceeded, true);
    assert.strictEqual(result.keyframingTurnedOff, 0);
  }

  // 5. Parameters the host will not switch off (probed: 9 hidden ones of 46) are reported, not claimed.
  {
    const world = makeWorld();
    world.audioClip = true;
    world.stubbornIndexes = [1, 3];
    const handlers = loadHandlers(world);
    const result = await handlers["timeline.applyAudioEffect"]({ payload: { displayName: "Bass" } });
    const component = world.chain.components[2];
    assert.strictEqual((await component.getParam(0)).varying, false);
    assert.strictEqual((await component.getParam(1)).varying, true, "this one will not switch off");
    assert.strictEqual(result.keyframingTurnedOff, 2);
    assert.strictEqual(result.keyframingLeftOn, 2);
    assert.strictEqual(result.verificationSucceeded, true, "the effect itself is applied");
  }

  // 6. Video transitions support START, END, and BOTH edges inside a single transaction.
  {
    const world = makeWorld();
    const handlers = loadHandlers(world);
    const startRes = await handlers["timeline.applyVideoTransition"]({
      payload: { matchName: "ADBE Cross Dissolve", position: "START" }
    });
    assert.strictEqual(startRes.position, "START");
    assert.strictEqual(startRes.appliedEdgeCount, 1);
    assert.strictEqual(startRes.transitionCountDelta, 1);

    const endRes = await handlers["timeline.applyVideoTransition"]({
      payload: { matchName: "ADBE Cross Dissolve", position: "END" }
    });
    assert.strictEqual(endRes.position, "END");
    assert.strictEqual(endRes.appliedEdgeCount, 1);
    assert.strictEqual(endRes.transitionCountDelta, 1);

    const bothRes = await handlers["timeline.applyVideoTransition"]({
      payload: { matchName: "ADBE Cross Dissolve", position: "BOTH" }
    });
    assert.strictEqual(bothRes.position, "BOTH");
    assert.strictEqual(bothRes.appliedEdgeCount, 2);
    assert.strictEqual(bothRes.transitionCountDelta, 2);
    assert.strictEqual(world.transactions.length, 3, "each apply is one compound transaction");
    assert.deepStrictEqual(
      world.transitionsApplied.map((t) => t.applyToStart),
      [true, false, true, false]
    );
  }

  console.log("Effect apply tests passed.");
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

process.on("exit", restoreModuleLoad);
