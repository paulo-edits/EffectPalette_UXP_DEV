"use strict";

// A native Nest is Premiere's own command, driven by the companion with a keystroke; the plugin then
// finds the sequence it created (timeline.organizeNativeNest), names it and files it in a bin.
// Premiere's dialog used to be typed into with the wanted name, which broke in two ways: with Caps
// Lock on the typed letters came out case-inverted, and "~" or "c-cedilla" stopped the typing and
// left the dialog open. The plugin names the nest instead, so any characters work: the sequence AND
// the clips of it on the timeline, which keep the name they were created with and used to show the
// dialog's text next to a correct name in the Project panel.
//
// Off-host: proves which names get set, not what Premiere does with them.

const assert = require("assert");
const { makeWorld, loadHandlers, restoreModuleLoad } = require("./fake-host.js");

function nestScenario(options) {
  const world = makeWorld();
  const settings = options || {};
  const renames = [];
  const wanted = settings.created || "Nested Sequence 01";

  const makeNameable = (label, initial, id) => ({
    id,
    name: initial,
    async getId() { return id; },
    async getName() { return this.name; },
    createSetNameAction(newName) { const self = this; return { apply() { self.name = newName; renames.push(`${label}->${newName}`); } }; }
  });

  const nestItem = makeNameable("sequence", wanted, "pi-new");
  const nestSequence = { name: wanted, guid: { toString: () => "guid-new" }, async getProjectItem() { return nestItem; } };
  const instanceVideo = makeNameable("video-instance", settings.instanceName || wanted, "inst-v");
  const instanceAudio = makeNameable("audio-instance", settings.instanceName || wanted, "inst-a");
  const unrelated = makeNameable("unrelated-clip", "Some other clip", "inst-x");
  instanceVideo.getProjectItem = async () => nestItem;
  instanceAudio.getProjectItem = async () => nestItem;
  unrelated.getProjectItem = async () => ({ ...makeNameable("other", "other", "pi-other") });

  const nestedBin = { isFolder: true, name: "Nested Clips", async getItems() { return nestedBin.items; }, items: [] };
  const root = {
    async getItems() { return [nestedBin]; },
    createMoveItemAction(item, bin) { return { apply() { bin.items.push(item); renames.push(`moved->${bin.name}`); } }; }
  };

  const original = world.sequence.getAudioTrackCount;
  world.project.getRootItem = async () => root;
  world.project.getSequences = async () => [
    { name: "Seq A", guid: { toString: () => "guid-seq-a" } },
    { name: "Seq B", guid: { toString: () => "guid-seq-b" } },
    nestSequence
  ];
  world.sequence.getVideoTrack = async () => ({
    getMediaType: async () => "V",
    getTrackItems: async () => [instanceVideo, unrelated]
  });
  world.sequence.getAudioTrackCount = async () => 1;
  world.sequence.getAudioTrack = async () => ({ getMediaType: async () => "A", getTrackItems: async () => [instanceAudio] });
  return { world, renames, nestItem, instanceVideo, instanceAudio, unrelated, restore: () => { world.sequence.getAudioTrackCount = original; } };
}

async function organize(handlers, name) {
  return handlers["timeline.organizeNativeNest"]({
    payload: { baselineSequenceGuids: ["guid-seq-a", "guid-seq-b"], name, binName: "Nested Clips" }
  });
}

async function run() {
  // 1. Premiere's dialog was confirmed with its own default name: the plugin names the nest, and its
  //    clips on the timeline, with the exact wanted text -- accents, "~" and mixed case included.
  {
    const wantedName = "VFX Shot - TRALALA ~ \u00e7\u00e3o \u00f1";
    const scenario = nestScenario();
    const handlers = loadHandlers(scenario.world);
    const result = await organize(handlers, wantedName);
    assert.strictEqual(result.found, true);
    assert.strictEqual(scenario.nestItem.name, wantedName);
    assert.strictEqual(scenario.instanceVideo.name, wantedName, "the video clip on the timeline");
    assert.strictEqual(scenario.instanceAudio.name, wantedName, "the audio clip on the timeline");
    assert.strictEqual(scenario.unrelated.name, "Some other clip", "a clip of something else is left alone");
    assert.ok(scenario.renames.includes("moved->Nested Clips"));
    assert.strictEqual(scenario.world.transactions.length, 2, "naming the sequence and its clips is one Undo step, the bin move the other");
  }

  // 2. The dialog was typed into with Caps Lock on: the clips carry the inverted text, the sequence
  //    too. Both are corrected.
  {
    const scenario = nestScenario({ created: "vfx sHOT - tralala", instanceName: "vfx sHOT - tralala" });
    const handlers = loadHandlers(scenario.world);
    await organize(handlers, "VFX Shot - TRALALA");
    assert.strictEqual(scenario.nestItem.name, "VFX Shot - TRALALA");
    assert.strictEqual(scenario.instanceVideo.name, "VFX Shot - TRALALA");
    assert.strictEqual(scenario.instanceAudio.name, "VFX Shot - TRALALA");
  }

  // 3. Nothing is renamed that already has the right name.
  {
    const scenario = nestScenario({ created: "Same", instanceName: "Same" });
    const handlers = loadHandlers(scenario.world);
    await organize(handlers, "Same");
    assert.ok(!scenario.renames.some((entry) => entry.includes("instance") || entry.startsWith("sequence")), scenario.renames.join(", "));
  }

  // 4. No name asked for (a blank name field): the clips keep whatever Premiere called them.
  {
    const scenario = nestScenario();
    const handlers = loadHandlers(scenario.world);
    await organize(handlers, "");
    assert.strictEqual(scenario.instanceVideo.name, "Nested Sequence 01");
  }

  console.log("Nest organize tests passed.");
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

process.on("exit", restoreModuleLoad);
