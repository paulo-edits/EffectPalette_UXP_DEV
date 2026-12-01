"use strict";

// diagnostics.read is what the companion asks during a Nest: which sequences exist (a codename,
// a snapshot to find the new one) and whether the selection spans several audio tracks. It
// used to rebuild the effect/transition catalogs every time -- thousands of names fetched from
// the host, three times per Nest -- though nothing reads them. Now it builds only what is asked.
//
// Off-host: proves which parts the handler builds, not how long Premiere takes to give them.

const assert = require("assert");
const { makeWorld, loadHandlers, restoreModuleLoad } = require("./fake-host.js");

async function read(payload) {
  const world = makeWorld();
  const handlers = loadHandlers(world);
  const data = await handlers["diagnostics.read"]({ payload: payload || {} });
  return { world, data };
}

async function run() {
  // Default: the project and the timeline selection, but not the catalogs.
  {
    const { world, data } = await read();
    assert.deepStrictEqual(data.project.sequenceNames, ["Seq A", "FXN-001"]);
    assert.deepStrictEqual(data.project.sequences.map((entry) => entry.guid), ["guid-seq-a", "guid-seq-b"]);
    assert.strictEqual(data.timelineSelection.count, 1);
    assert.strictEqual(data.catalogs, undefined, "catalogs are opt-in");
    assert.strictEqual(world.calls.catalogs, 0, "no host call fetched a catalog");
  }

  // Selection only (the multi-audio-track check): no sequence list, no project selection.
  {
    const { world, data } = await read({ include: ["selection"] });
    assert.strictEqual(data.timelineSelection.count, 1);
    assert.strictEqual(data.timelineSelection.items[0].trackIndex, 0);
    assert.strictEqual(data.project, null);
    assert.strictEqual(world.calls.sequences, 0);
    assert.strictEqual(world.calls.projectSelection, 0);
    assert.strictEqual(world.calls.catalogs, 0);
  }

  // Project only (codename, snapshot): the sequence list, without reading the selection.
  {
    const { world, data } = await read({ include: ["project"] });
    assert.deepStrictEqual(data.project.sequenceNames, ["Seq A", "FXN-001"]);
    assert.strictEqual(data.timelineSelection.count, 0);
    assert.strictEqual(world.calls.selection, 0);
    assert.strictEqual(world.calls.projectSelection, 0);
    assert.strictEqual(world.calls.catalogs, 0);
  }

  // Catalogs still available when asked for.
  {
    const { world, data } = await read({ include: ["catalogs"] });
    assert.strictEqual(data.catalogs.videoTransitions.count, 1);
    assert.ok(world.calls.catalogs > 0);
  }

  console.log("Diagnostics read tests passed.");
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

process.on("exit", restoreModuleLoad);
