"use strict";

// A fake Premiere host, enough of `premierepro` and `uxp` to load the real index.js and call its
// action handlers off-host. It proves the handlers' logic, never how Premiere behaves.

const assert = require("assert");
const Module = require("module");

const PRESET_XML = `<Root>
  <BinTreeItem ObjectID="1"><TreeItemBase><Name>Presets</Name></TreeItemBase>
    <Items><Item Index="0" ObjectRef="10"/></Items></BinTreeItem>
  <TreeItem ObjectID="10"><TreeItemBase><Name>Test Preset</Name><Data ObjectRef="11"/></TreeItemBase></TreeItem>
  <FilterPresetItem ObjectID="11"><FilterPresets><FilterPreset Index="0" ObjectRef="12"/></FilterPresets></FilterPresetItem>
  <FilterPreset ObjectID="12"><Component ObjectRef="13"/><MediaType>video</MediaType>
    <FilterMatchName>AE.ADBE Gaussian Blur 2</FilterMatchName><AnchorInPoint>0</AnchorInPoint></FilterPreset>
  <VideoFilterComponent ObjectID="13"><Component><DisplayName>Gaussian Blur</DisplayName>
    <Params><Param Index="0" ObjectRef="14"/><Param Index="1" ObjectRef="15"/></Params></Component></VideoFilterComponent>
  <VideoComponentParam ObjectID="14"><Name>Blurriness</Name><ParameterControlType>8</ParameterControlType>
    <Keyframes></Keyframes><ParameterID>1</ParameterID><IsTimeVarying>false</IsTimeVarying>
    <StartKeyframe>0,5.,0,0,0,0,0,0</StartKeyframe></VideoComponentParam>
  <VideoComponentParam ObjectID="15"><Name>Dimensions</Name><ParameterControlType>7</ParameterControlType>
    <Keyframes></Keyframes><ParameterID>2</ParameterID><IsTimeVarying>false</IsTimeVarying>
    <StartKeyframe>0,1,0,0,0,0,0,0</StartKeyframe></VideoComponentParam>
</Root>`;


// ---- a fake host --------------------------------------------------------------------------

function fixedComponent(matchName) {
  return { matchName, async getMatchName() { return matchName; } };
}

function makeWorld() {
  const world = {
    // The order Premiere reports for a clip with no effects (probed on the real host).
    chain: { components: [fixedComponent("AE.ADBE Opacity"), fixedComponent("AE.ADBE Motion")] },
    transitionsApplied: [],
    transactions: [],
    keyframes: {},
    calls: { sequences: 0, selection: 0, projectSelection: 0, catalogs: 0 },
    // Test hooks.
    rejectTransaction: (_name) => false,
    failKeyframeOn: null,           // parameter index whose createKeyframe throws
    onKeyframeFailure: () => {}
  };

  const makeParam = (component, index) => ({
    displayName: `param ${index}`,
    varying: Boolean(component.startsKeyframed),   // the host hands an audio effect over keyframe-enabled
    async isTimeVarying() { return this.varying; },
    async createKeyframe(value) {
      if (world.failKeyframeOn === index) {
        world.onKeyframeFailure();
        throw new Error("host rejected the value");
      }
      const keyframe = { value };
      (world.keyframes[index] = world.keyframes[index] || []).push(keyframe);
      return keyframe;
    },
    createSetValueAction(keyframe, isTimeVarying) {
      const param = this;
      return { apply() { component.written = (component.written || 0) + 1; if (isTimeVarying === false) param.varying = false; } };
    },
    createSetTimeVaryingAction(flag) {
      const param = this;
      // On the real host some parameters ignore this (probed: 9 of the Parametric Equalizer's 46).
      return { apply() { if (!(component.stubbornIndexes || []).includes(index)) param.varying = flag; } };
    },
    createAddKeyframeAction: () => ({ apply() {} }),
    async getStartValue() { return 0; }
  });

  const makeComponent = (matchName, options) => {
    const settings = options || {};
    const params = {};
    const component = {
      matchName,
      startsKeyframed: Boolean(settings.startsKeyframed),
      stubbornIndexes: settings.stubbornIndexes,
      params,
      async getMatchName() { return matchName; },
      async getDisplayName() { return settings.displayName || "Gaussian Blur"; },
      async getParamCount() { return settings.paramCount || 2; },
      async getParam(index) { return (params[index] = params[index] || makeParam(component, index)); }
    };
    if (settings.paramsOnlyInChain) {
      // The real host: AudioFilterFactory.createComponentByDisplayName returns an object that cannot
      // be asked for its parameters until it has been inserted into a clip's chain (probed).
      const methods = { getParamCount: component.getParamCount, getParam: component.getParam };
      delete component.getParamCount;
      delete component.getParam;
      component.enterChain = () => Object.assign(component, methods);
    }
    return component;
  };

  const chain = {
    async getComponentCount() { return world.chain.components.length; },
    async getComponentAtIndex(index) { return world.chain.components[index]; },
    createAppendComponentAction: (component) => ({
      apply() { world.chain.components.push(component); if (component.enterChain) component.enterChain(); }
    }),
    createInsertComponentAction: (component, index) => ({
      apply() { world.chain.components.splice(index, 0, component); if (component.enterChain) component.enterChain(); }
    }),
    createRemoveComponentAction: (component) => ({
      apply() {
        const at = world.chain.components.indexOf(component);
        if (at >= 0) world.chain.components.splice(at, 1);
      }
    })
  };

  const clip = {
    async getMediaType() { return world.audioClip ? "A" : "V"; },
    async getName() { return "Clip 1"; },
    async getTrackIndex() { return 0; },
    async getType() { return 1; },
    async getDuration() { return { seconds: world.clipSeconds || 10 }; },
    async getInPoint() { return { add: (t) => t }; },
    async getComponentChain() { return chain; },
    createAddVideoTransitionAction(transition, options) {
      return {
        apply() {
          world.transitionsApplied.push({
            matchName: transition.matchName,
            applyToStart: Boolean(options.applyToStart),
          });
        }
      };
    }
  };

  const sequence = {
    name: "Seq A",
    guid: { toString: () => "guid-seq-a" },
    async getSelection() { world.calls.selection += 1; return { getTrackItems: async () => [clip] }; },
    async getSettings() { return { getVideoFrameRate: async () => ({ value: 30 }) }; },
    async getVideoTrackCount() { return 1; },
    async getVideoTrack() {
      return {
        getMediaType: async () => "V",
        getTrackItems: async (itemType) =>
          itemType === world.premiere.Constants.TrackItemType.TRANSITION ? world.transitionsApplied : [clip],
      };
    },
    async getAudioTrackCount() { return world.audioClip ? 1 : 0; },
    async getAudioTrack() {
      if (!world.audioClip) throw new Error("no audio tracks");
      return { getMediaType: async () => "A" };
    }
  };

  const project = {
    lockedAccess(fn) { fn(); },
    executeTransaction(fn, name) {
      const compound = { actions: [], addAction(action) { this.actions.push(action); } };
      fn(compound);
      const rejected = world.rejectTransaction(name);
      world.transactions.push({ name, rejected });
      if (rejected) return false;
      compound.actions.forEach((action) => action.apply());
      return true;
    },
    name: "Fake project",
    guid: { toString: () => "guid-project" },
    async getSequences() {
      world.calls.sequences += 1;
      return [sequence, { name: "FXN-001", guid: { toString: () => "guid-seq-b" } }];
    },
    async getActiveSequence() { return sequence; }
  };

  world.project = project;
  world.sequence = sequence;
  world.premiere = {
    Project: { getActiveProject: async () => project },
    VideoFilterFactory: {
      createComponent: async (matchName) => makeComponent(matchName),
      getDisplayNames: async () => { world.calls.catalogs += 1; return ["Gaussian Blur (Legacy)", "Tint"]; },
      getMatchNames: async () => { world.calls.catalogs += 1; return ["AE.ADBE Gaussian Blur 2", "AE.ADBE Tint"]; }
    },
    AudioFilterFactory: {
      getDisplayNames: async () => { world.calls.catalogs += 1; return ["Bass", "Treble"]; },
      createComponentByDisplayName: async (displayName) =>
        makeComponent(`audio:${displayName}`, {
          displayName, paramCount: 4, startsKeyframed: true, paramsOnlyInChain: true, stubbornIndexes: world.stubbornIndexes
        })
    },
    TransitionFactory: {
      getVideoTransitionMatchNames: async () => { world.calls.catalogs += 1; return ["ADBE Cross Dissolve"]; },
      createVideoTransition: async (matchName) => ({ matchName }),
    },
    AddTransitionOptions: () => {
      const opts = { applyToStart: true, setApplyToStart(flag) { opts.applyToStart = Boolean(flag); } };
      return opts;
    },
    ProjectUtils: {
      getSelection: async () => { world.calls.projectSelection += 1; return { getItems: async () => [] }; }
    },
    PointF: class { constructor(x, y) { this.x = x; this.y = y; } },
    Color: class {},
    TickTime: { createWithSeconds: (seconds) => ({ seconds }) },
    FolderItem: { cast: (item) => { if (!item || !item.isFolder) throw new Error("not a folder"); return item; } },
    Constants: { InterpolationMode: { LINEAR: 1 }, TrackItemType: { CLIP: 1, TRANSITION: 2 } }
  };
  return world;
}

// ---- load index.js against the fake -------------------------------------------------------

const originalLoad = Module._load;
let currentWorld = null;
let setupConfig = null;
const fakeUxp = {
  entrypoints: { setup: (config) => { setupConfig = config; } },
  host: { name: "fake" },
  versions: { uxp: "0" },
  storage: {
    localFileSystem: {
      getEntryWithUrl: async () => ({ name: "presets.prfpset", read: async () => currentWorld.presetXml || PRESET_XML })
    }
  }
};
global.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };

// index.js requires "uxp" again inside its functions, so the hook stays installed for the
// whole run (and is removed at the end), not just while the module loads.
Module._load = function (request, ...rest) {
  if (request === "uxp") return fakeUxp;
  if (request === "premierepro") return currentWorld.premiere;
  return originalLoad.call(this, request, ...rest);
};

function loadHandlers(world) {
  currentWorld = world;
  const transport = require("../transport.js");
  let handlers = null;
  transport.start = (given) => { handlers = given; };
  delete require.cache[require.resolve("../index.js")];
  require("../index.js");
  setupConfig.plugin.create();
  assert.ok(handlers, "index.js must hand its action handlers to the transport");
  return handlers;
}


const TICKS = 254016000000;
// 14 fields per keyframe: ticks, value, 2 reserved, in/out speed + influence (4..7), interpolation
// codes (8, 9), spatial tangents (10..13). The path of the point parameter is curved.
function movingPresetXml(seconds) {
  const END = Math.round(seconds * TICKS);
  return `<Root>
  <BinTreeItem ObjectID="1"><TreeItemBase><Name>Presets</Name></TreeItemBase>
    <Items><Item Index="0" ObjectRef="10"/></Items></BinTreeItem>
  <TreeItem ObjectID="10"><TreeItemBase><Name>Moving</Name><Data ObjectRef="11"/></TreeItemBase></TreeItem>
  <FilterPresetItem ObjectID="11"><FilterPresets><FilterPreset Index="0" ObjectRef="12"/></FilterPresets></FilterPresetItem>
  <FilterPreset ObjectID="12"><Component ObjectRef="13"/><MediaType>video</MediaType>
    <FilterMatchName>AE.ADBE Geometry2</FilterMatchName><AnchorInPoint>0</AnchorInPoint></FilterPreset>
  <VideoFilterComponent ObjectID="13"><Component><DisplayName>Transform</DisplayName>
    <Params><Param Index="0" ObjectRef="14"/><Param Index="1" ObjectRef="15"/></Params></Component></VideoFilterComponent>
  <VideoComponentParam ObjectID="14"><Name>Position</Name><ParameterControlType>6</ParameterControlType>
    <Keyframes>0,0.5:0.5,0,0,0.4,0.33,0.2,0.4,5,5,0,0,0.2,0.3;${END},0.75:0.25,0,0,0.1,0.5,0,0.33,5,5,-0.1,0.2,0,0</Keyframes>
    <ParameterID>1</ParameterID><IsTimeVarying>true</IsTimeVarying><StartKeyframe>0,0.5:0.5,0,0,0,0,0,0</StartKeyframe></VideoComponentParam>
  <VideoComponentParam ObjectID="15"><Name>Scale</Name><ParameterControlType>8</ParameterControlType>
    <Keyframes>0,100,0,0,0,0.33,0,0.33;${END},150,0,0,0,0.33,0,0.33</Keyframes>
    <ParameterID>2</ParameterID><IsTimeVarying>true</IsTimeVarying><StartKeyframe>0,100,0,0,0,0,0,0</StartKeyframe></VideoComponentParam>
</Root>`;
}

module.exports = { movingPresetXml, TICKS, makeWorld, loadHandlers, PRESET_XML, restoreModuleLoad: () => { Module._load = originalLoad; } };
