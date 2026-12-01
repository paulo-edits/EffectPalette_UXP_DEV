"use strict";

// timeline.applyImportedEffectPreset inserts a preset's effects in one transaction and writes
// their parameters in a second one. If the second fails, the effects used to stay on the clip
// at their default values -- a preset applied by half. These drive the real handler in
// index.js against a fake `premierepro` host to pin down that the inserted effects are taken
// out again, and that nothing is removed that the preset did not put there.
//
// Off-host: this proves the handler's logic, not how Premiere behaves. Whether
// createRemoveComponentAction really removes an appended effect is a host test.

const assert = require("assert");
const { makeWorld, loadHandlers, restoreModuleLoad } = require("./fake-host.js");

async function applyPreset(handlers, extraPayload) {
  await handlers["catalog.effectPresets.readFromPath"]({ payload: { path: "C:\\x\\presets.prfpset" } });
  return handlers["timeline.applyImportedEffectPreset"]({
    payload: Object.assign({ name: "Test Preset", category: "", reconstructEasing: false }, extraPayload)
  });
}

const insertedCount = (world) => world.chain.components.length - 2;
const names = (world) => world.transactions.map((t) => t.name);

async function run() {
  // 1. Success: both transactions land, nothing is removed, and deep parameter readback is skipped by default.
  {
    const world = makeWorld();
    const result = await applyPreset(loadHandlers(world));
    assert.strictEqual(insertedCount(world), 1, "the preset's effect stays on the clip");
    assert.strictEqual(result.parameterTransactionSucceeded, true);
    assert.deepStrictEqual(result.perClip[0].verification, [], "deep readback is skipped unless requested");
    assert.ok(!names(world).some((name) => /Remove/.test(name)), "a good apply removes nothing");

    const verified = await applyPreset(loadHandlers(makeWorld()), { includeVerification: true });
    assert.strictEqual(verified.perClip[0].verification.length, 1);
    assert.strictEqual(verified.perClip[0].verification[0].parameters.length, 2);
  }

  // 2. A parameter the host rejects after the effects went in: they are taken out again.
  {
    const world = makeWorld();
    world.failKeyframeOn = 1;
    await assert.rejects(
      () => applyPreset(loadHandlers(world)),
      (error) => /host rejected the value/.test(error.message) && /removed/i.test(error.message)
        && !/Undo once/.test(error.message)
    );
    assert.strictEqual(insertedCount(world), 0, "the half-applied effect is gone");
    assert.deepStrictEqual(world.chain.components.map((c) => c.matchName), ["AE.ADBE Opacity", "AE.ADBE Motion"]);
    assert.ok(names(world).some((name) => /Remove/.test(name)));
  }

  // 3. The parameter transaction itself is rejected: same.
  {
    const world = makeWorld();
    world.rejectTransaction = (name) => /Apply Test Preset/.test(name);
    await assert.rejects(() => applyPreset(loadHandlers(world)), /removed/i);
    assert.strictEqual(insertedCount(world), 0);
  }

  // 4. The removal is rejected too: nothing is claimed, and the user is told to Undo.
  {
    const world = makeWorld();
    world.failKeyframeOn = 1;
    world.rejectTransaction = (name) => /Remove/.test(name);
    await assert.rejects(
      () => applyPreset(loadHandlers(world)),
      (error) => /Undo/.test(error.message) && !/were removed/i.test(error.message)
    );
    assert.strictEqual(insertedCount(world), 1, "the effect is still there, and the message says so");
  }

  // 5. The clip's chain changed behind our back: remove nothing that is not the preset's.
  {
    const world = makeWorld();
    world.failKeyframeOn = 1;
    world.onKeyframeFailure = () => world.chain.components.push({ matchName: "Someone Elses" });
    await assert.rejects(() => applyPreset(loadHandlers(world)), /Undo/);
    assert.ok(world.chain.components.some((c) => c.matchName === "Someone Elses"));
    assert.ok(!names(world).some((name) => /Remove/.test(name)), "no removal on an unexpected chain");
  }

  console.log("Preset rollback tests passed.");
}

process.on("exit", restoreModuleLoad);

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
