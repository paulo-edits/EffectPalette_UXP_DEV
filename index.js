"use strict";

const { entrypoints, host, versions } = require("uxp");
const premiere = require("premierepro");
const executionAdapter = require("./execution-adapter.js");
const transport = require("./transport.js");
let importedEffectPresetCatalog = null;
// A persistent token (require("uxp").storage) survives plugin reloads, so the user picks the
// .prfpset file once instead of every session - the zero-configuration bar the transport is held to.
const PRESET_CATALOG_TOKEN_KEY = "fxpalette.importedPresetCatalog.persistentToken";

function guidToString(guid) {
  return guid && typeof guid.toString === "function" ? guid.toString() : null;
}

async function describeProjectItem(item) {
  return {
    name: item.name || null,
    type: typeof item.type === "number" ? item.type : null,
    id: typeof item.getId === "function" ? await item.getId() : null,
    colorLabelIndex: typeof item.getColorLabelIndex === "function" ? await item.getColorLabelIndex() : null
  };
}

async function describeTrackItem(item, audioMediaTypes) {
  const projectItem = typeof item.getProjectItem === "function" ? await item.getProjectItem() : null;
  const mediaType = typeof item.getMediaType === "function" ? guidToString(await item.getMediaType()) : null;
  let durationSeconds = null;
  if (typeof item.getDuration === "function") {
    try {
      const duration = await item.getDuration();
      if (duration && typeof duration.seconds === "number" && Number.isFinite(duration.seconds)) {
        durationSeconds = duration.seconds;
      }
    } catch (_error) {
      durationSeconds = null;
    }
  }
  return {
    name: typeof item.getName === "function" ? await item.getName() : null,
    type: typeof item.getType === "function" ? await item.getType() : null,
    trackIndex: typeof item.getTrackIndex === "function" ? await item.getTrackIndex() : null,
    durationSeconds,
    mediaType,
    // Same classification every apply-effect/transition handler already does (compare against the
    // sequence's own audio-track media types) - just exposed here as a read instead of a side effect.
    isAudio: audioMediaTypes instanceof Set ? audioMediaTypes.has(mediaType) : null,
    projectItem: projectItem ? {
      name: projectItem.name || null,
      id: typeof projectItem.getId === "function" ? await projectItem.getId() : null
    } : null
  };
}

async function readCatalogs() {
  const videoDisplayNames = await premiere.VideoFilterFactory.getDisplayNames();
  const videoMatchNames = await premiere.VideoFilterFactory.getMatchNames();
  const audioDisplayNames = await premiere.AudioFilterFactory.getDisplayNames();
  const videoTransitionMatchNames = await premiere.TransitionFactory.getVideoTransitionMatchNames();

  return {
    videoEffects: {
      count: videoMatchNames.length,
      displayNameCount: videoDisplayNames.length,
      sampleDisplayNames: videoDisplayNames.slice(0, 20),
      sampleMatchNames: videoMatchNames.slice(0, 20)
    },
    audioEffects: {
      count: audioDisplayNames.length,
      sampleDisplayNames: audioDisplayNames.slice(0, 20)
    },
    videoTransitions: {
      count: videoTransitionMatchNames.length,
      sampleMatchNames: videoTransitionMatchNames.slice(0, 20)
    },
    effectPresets: {
      status: "unknown",
      reason: "No official effect-preset catalog API identified in the current Premiere UXP reference."
    }
  };
}

async function readVideoTransitionCatalog() {
  const matchNames = await premiere.TransitionFactory.getVideoTransitionMatchNames();
  return {
    count: matchNames.length,
    matchNames,
    displayNamesAvailable: false,
    positionalMappingAvailable: false
  };
}

async function readVideoEffectCatalog() {
  const matchNames = await premiere.VideoFilterFactory.getMatchNames();
  const displayNames = await premiere.VideoFilterFactory.getDisplayNames();
  // Audio piggybacks on this same action/response rather than a separate one: applyAudioEffectToSelection
  // already resolves by display name only (AudioFilterFactory has no getMatchNames/matchName-based
  // creation at all, confirmed against the official reference), so the catalog side needs nothing
  // beyond what's already used for application - no separate identity concern to track for it the
  // way video's same-index-candidate guess needs the matchNames array for.
  const audioDisplayNames = await premiere.AudioFilterFactory.getDisplayNames();
  return {
    hostVersion: host && host.version ? String(host.version) : null,
    matchNameCount: matchNames.length,
    displayNameCount: displayNames.length,
    matchNames,
    displayNames,
    audioDisplayNames,
    positionalPairingAssumed: false,
    warning: "The arrays are exported as independent evidence; Adobe does not document positional correspondence."
  };
}

// The effects every clip has and Premiere keeps first in its chain. (Time Remapping is listed too
// in case a host reports it there; on the host this was probed on, the chain of a clean clip was
// Opacity, Motion.)
// "AE.ADBE Graphic Group" is the Vector Motion of a text/shape clip: its content (Text, Shape) comes after
// it, and an effect has to sit between the two (probed on the host: Opacity, Motion, Graphic Group,
// <effect>, Text). Before the group, or after the content, the effect is not applied to the graphic.
const FIXED_VIDEO_COMPONENT_MATCH_NAMES = new Set([
  "AE.ADBE Opacity", "AE.ADBE Motion", "AE.ADBE Time Remapping", "AE.ADBE Graphic Group",
]);

const FIXED_AUDIO_COMPONENT_MATCH_NAMES = new Set([
  "AE.ADBE Volume", "AE.ADBE Channel Volume", "AE.ADBE Panner",
  "Internal Audio Volume", "Internal Audio Channel Volume", "Internal Audio Panner",
]);

// Where Premiere itself puts a video effect applied by hand: the first slot after the fixed ones.
// Its Effect Controls shows a clip's standard effects in the reverse of chain order, so that slot is
// the bottom of the list, below the effects already there. Appending at the end of the chain, as this
// used to, put every new effect above the ones applied before it.
async function firstEffectIndex(chain) {
  const count = await chain.getComponentCount();
  let index = 0;
  while (index < count) {
    const component = await chain.getComponentAtIndex(index);
    if (!FIXED_VIDEO_COMPONENT_MATCH_NAMES.has(await component.getMatchName())) break;
    index += 1;
  }
  return index;
}

async function applyVideoEffectToSelection(action) {
  const requestedMatchName = typeof action.payload.matchName === "string"
    ? action.payload.matchName.trim()
    : "";
  if (!requestedMatchName) throw new Error("A video-effect match name is required.");

  const availableMatchNames = await premiere.VideoFilterFactory.getMatchNames();
  const matchName = availableMatchNames.find((candidate) => candidate === requestedMatchName);
  if (!matchName) throw new Error("Video-effect match name was not found in the official runtime catalog.");

  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("Open a project before applying a video effect.");
  const sequence = await project.getActiveSequence();
  if (!sequence) throw new Error("Open a sequence before applying a video effect.");

  const selection = await sequence.getSelection();
  const selectedItems = selection ? await selection.getTrackItems() : [];
  const videoMediaTypes = new Set();
  const videoTrackCount = await sequence.getVideoTrackCount();
  for (let trackIndex = 0; trackIndex < videoTrackCount; trackIndex += 1) {
    const videoTrack = await sequence.getVideoTrack(trackIndex);
    videoMediaTypes.add(guidToString(await videoTrack.getMediaType()));
  }
  const selectedItemsWithMediaType = await Promise.all(
    (Array.isArray(selectedItems) ? selectedItems : []).map(async (item) => ({
      item,
      mediaType: guidToString(await item.getMediaType())
    }))
  );
  const selectedVideoClips = selectedItemsWithMediaType
    .filter((entry) => videoMediaTypes.has(entry.mediaType))
    .map((entry) => entry.item);
  if (selectedVideoClips.length === 0) {
    throw new Error("Select at least one video clip in the Timeline.");
  }

  const componentChains = await Promise.all(
    selectedVideoClips.map((item) => item.getComponentChain())
  );
  const componentCountsBefore = await Promise.all(
    componentChains.map((chain) => chain.getComponentCount())
  );
  const insertionIndexes = await Promise.all(componentChains.map((chain) => firstEffectIndex(chain)));
  const components = await Promise.all(
    selectedVideoClips.map(() => premiere.VideoFilterFactory.createComponent(matchName))
  );

  let transactionSucceeded = false;
  project.lockedAccess(() => {
    const actions = componentChains.map((chain, index) =>
      chain.createInsertComponentAction(components[index], insertionIndexes[index])
    );
    transactionSucceeded = project.executeTransaction((compoundAction) => {
      actions.forEach((itemAction) => compoundAction.addAction(itemAction));
    }, `FX.palette: Apply video effect ${matchName}`);
  });

  if (!transactionSucceeded) throw new Error("Premiere rejected the video-effect transaction.");
  const verification = await Promise.all(componentChains.map(async (chain, index) => {
    try {
      const componentCountAfter = await chain.getComponentCount();
      const expectedComponentIndex = insertionIndexes[index];
      const insertedComponent = componentCountAfter > expectedComponentIndex
        ? await chain.getComponentAtIndex(expectedComponentIndex)
        : null;
      const verifiedMatchName = insertedComponent && typeof insertedComponent.getMatchName === "function"
        ? await insertedComponent.getMatchName()
        : null;
      const displayName = insertedComponent && typeof insertedComponent.getDisplayName === "function"
        ? await insertedComponent.getDisplayName()
        : null;

      return {
        clipName: typeof selectedVideoClips[index].getName === "function"
          ? await selectedVideoClips[index].getName()
          : null,
        componentCountBefore: componentCountsBefore[index],
        componentCountAfter,
        expectedComponentIndex,
        appended: componentCountAfter === componentCountsBefore[index] + 1,
        requestedMatchName: matchName,
        verifiedMatchName,
        displayName,
        identityMatchesRequest: verifiedMatchName === matchName
      };
    } catch (error) {
      return {
        requestedMatchName: matchName,
        verified: false,
        error: error && error.message ? error.message : String(error)
      };
    }
  }));

  return {
    affectedItemCount: selectedVideoClips.length,
    matchName,
    verificationSucceeded: verification.every((item) =>
      item.appended === true && item.identityMatchesRequest === true && typeof item.displayName === "string"
    ),
    verification,
    undoable: true
  };
}

function serializePresetProbeValue(value) {
  if (value == null || typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return value;
  }
  if (Array.isArray(value)) return value.map(serializePresetProbeValue);

  const result = {};
  ["value", "x", "y", "red", "green", "blue", "alpha", "ticks", "seconds"].forEach((key) => {
    try {
      if (value[key] !== undefined && value[key] !== value) {
        result[key] = serializePresetProbeValue(value[key]);
      }
    } catch (_) { /* Some host proxy properties can throw when read. */ }
  });
  return Object.keys(result).length > 0
    ? result
    : { hostType: value.constructor && value.constructor.name ? value.constructor.name : typeof value };
}

function cubicBezierCoordinate(t, firstControl, secondControl) {
  const inverse = 1 - t;
  return (3 * inverse * inverse * t * firstControl) + (3 * inverse * t * t * secondControl) + (t * t * t);
}

function cubicBezierProgress(progress, x1, y1, x2, y2) {
  let low = 0;
  let high = 1;
  let parameter = progress;
  // 30 bisection steps resolve the parameter below float32 storage precision, so the solver stops
  // being a measurable error source next to the host's own values.
  for (let index = 0; index < 30; index += 1) {
    parameter = (low + high) / 2;
    const x = cubicBezierCoordinate(parameter, x1, x2);
    if (x < progress) low = parameter;
    else high = parameter;
  }
  return cubicBezierCoordinate(parameter, y1, y2);
}

async function getSequenceFramesPerSecond(sequence) {
  const settings = await sequence.getSettings();
  if (settings && typeof settings.getVideoFrameRate === "function") {
    const frameRate = await settings.getVideoFrameRate();
    if (frameRate && Number(frameRate.value) > 0) return Number(frameRate.value);
  }
  const timebase = Number(await sequence.getTimebase());
  if (timebase > 0) return 254016000000 / timebase;
  throw new Error("The sequence frame rate could not be read through the official API.");
}

async function getSelectedVideoClips(sequence) {
  const selection = await sequence.getSelection();
  const selectedItems = selection ? await selection.getTrackItems() : [];
  const videoMediaTypes = new Set();
  for (let index = 0; index < await sequence.getVideoTrackCount(); index += 1) {
    videoMediaTypes.add(guidToString(await (await sequence.getVideoTrack(index)).getMediaType()));
  }
  const clips = [];
  for (const item of Array.isArray(selectedItems) ? selectedItems : []) {
    if (videoMediaTypes.has(guidToString(await item.getMediaType()))) clips.push(item);
  }
  if (clips.length === 0) throw new Error("Select at least one video clip.");
  return clips;
}

async function getSelectedAudioClips(sequence) {
  const selection = await sequence.getSelection();
  const selectedItems = selection ? await selection.getTrackItems() : [];
  const audioMediaTypes = new Set();
  for (let index = 0; index < await sequence.getAudioTrackCount(); index += 1) {
    audioMediaTypes.add(guidToString(await (await sequence.getAudioTrack(index)).getMediaType()));
  }
  const clips = [];
  for (const item of Array.isArray(selectedItems) ? selectedItems : []) {
    if (audioMediaTypes.has(guidToString(await item.getMediaType()))) clips.push(item);
  }
  if (clips.length === 0) throw new Error("Select at least one audio clip.");
  return clips;
}

// Premiere's .prfpset serializes one AudioFilterComponent per channel configuration an audio effect
// instance could run under (mono/stereo/5.1/...), not one per logical application: three entries
// with the same identity are three variants of one effect, not three effects to apply. The official
// AudioFilterFactory.createComponentByDisplayName(displayName, item) is channel-aware from the
// target item and only ever needs one component, matching the single component the already-tested
// timeline.applyAudioEffect probe produces per clip - so reconstruction must collapse these variants
// back to one before creating anything, never apply all of them.
//
// Which variant is authoritative cannot be decided by matching the target's actual channel count:
// the official UXP surface has no channel-count accessor on AudioClipTrackItem (confirmed absent
// from the reference and from a documented gap versus ExtendScript's getAudioChannelMapping()).
// Host evidence instead points to file order: PRESET TEST + DISTORTION's first-listed variant
// (FilterPreset Index 0) was the one a manual drag onto the actual (stereo) source clip reproduced,
// while the later-listed mono/5.1 variants held unrelated values. A majority-vote-by-value heuristic
// tried first picked those later variants instead and was measurably wrong; first-in-file-order is
// this project's current best explanation, not a confirmed general rule.
function dedupeAudioFilterVariants(filters) {
  const seenMatchNames = new Set();
  return filters.filter((filter) => {
    if (!filter.isAudio) return true;
    if (seenMatchNames.has(filter.matchName)) return false;
    seenMatchNames.add(filter.matchName);
    return true;
  });
}

async function findLastComponentByMatchName(chain, matchName) {
  for (let index = (await chain.getComponentCount()) - 1; index >= 0; index -= 1) {
    const component = await chain.getComponentAtIndex(index);
    if (await component.getMatchName() === matchName) return { component, index };
  }
  return null;
}

function createHostValue(captured) {
  if (captured.type === "point") return new premiere.PointF(captured.value[0], captured.value[1]);
  if (["number", "boolean", "string"].includes(captured.type)) return captured.value;
  throw new Error(`Unsupported captured value type: ${captured.type}`);
}

function decodeXmlText(value) {
  return String(value || "")
    .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, "\"")
    .replace(/&apos;/g, "'").replace(/&amp;/g, "&")
    .replace(/&#(\d+);/g, (_, number) => String.fromCharCode(Number(number)))
    .replace(/&#x([0-9a-f]+);/gi, (_, number) => String.fromCharCode(parseInt(number, 16)));
}

function parseXmlTree(xml) {
  const root = { tagName: "#document", attributes: {}, children: [], text: "" };
  const stack = [root];
  const tokens = String(xml).match(/<!\[CDATA\[[\s\S]*?\]\]>|<!--[\s\S]*?-->|<\?[\s\S]*?\?>|<[^>]+>|[^<]+/g) || [];
  tokens.forEach((token) => {
    if (token.startsWith("<?") || token.startsWith("<!--") || /^<!DOCTYPE/i.test(token)) return;
    if (token.startsWith("<![CDATA[")) {
      stack[stack.length - 1].text += token.slice(9, -3);
      return;
    }
    if (token.startsWith("</")) { if (stack.length > 1) stack.pop(); return; }
    if (token.startsWith("<")) {
      const selfClosing = /\/\s*>$/.test(token);
      const content = token.slice(1, selfClosing ? token.lastIndexOf("/") : -1).trim();
      const nameMatch = content.match(/^([^\s/>]+)/);
      if (!nameMatch || nameMatch[1].startsWith("!")) return;
      const node = { tagName: nameMatch[1], attributes: {}, children: [], text: "" };
      const attributeText = content.slice(nameMatch[0].length);
      const attributePattern = /([^\s=]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g;
      let match;
      while ((match = attributePattern.exec(attributeText))) node.attributes[match[1]] = decodeXmlText(match[2] !== undefined ? match[2] : match[3]);
      stack[stack.length - 1].children.push(node);
      if (!selfClosing) stack.push(node);
      return;
    }
    stack[stack.length - 1].text += decodeXmlText(token);
  });
  return root;
}

function xmlDescendants(node, tagName, output) {
  const result = output || [];
  (node.children || []).forEach((child) => {
    if (!tagName || child.tagName === tagName) result.push(child);
    xmlDescendants(child, tagName, result);
  });
  return result;
}

function xmlChild(node, tagName) {
  return (node && node.children || []).find((child) => child.tagName === tagName) || null;
}

function xmlPath(node, path) {
  return path.reduce((current, tagName) => xmlChild(current, tagName), node);
}

function xmlText(node) {
  if (!node) return "";
  return (String(node.text || "") + (node.children || []).map(xmlText).join("")).trim();
}

function parsePrfpsetCatalog(xml) {
  const documentNode = parseXmlTree(xml);
  const objectIndex = {};
  xmlDescendants(documentNode).forEach((element) => {
    if (element.attributes.ObjectID) objectIndex[element.attributes.ObjectID] = element;
  });
  let rootBin = null;
  for (const bin of xmlDescendants(documentNode, "BinTreeItem")) {
    if (xmlText(xmlPath(bin, ["TreeItemBase", "Name"])) === "Presets") { rootBin = bin; break; }
  }
  if (!rootBin) throw new Error("The selected file contains no root Presets bin.");
  const presets = [];
  function traverse(binElement, categoryParts) {
    const itemsContainer = xmlChild(binElement, "Items");
    const items = itemsContainer ? Array.from(itemsContainer.children || []).filter((child) => child.tagName === "Item") : [];
    items.forEach((item) => {
      const element = objectIndex[item.attributes.ObjectRef];
      if (!element) return;
      if (element.tagName === "BinTreeItem") {
        traverse(element, categoryParts.concat(xmlText(xmlPath(element, ["TreeItemBase", "Name"])) || "?"));
        return;
      }
      if (element.tagName !== "TreeItem") return;
      const dataRef = xmlPath(element, ["TreeItemBase", "Data"]);
      const dataElement = dataRef ? objectIndex[dataRef.attributes.ObjectRef] : null;
      if (!dataElement) return;
      const filters = [];
      const filterPresets = xmlPath(dataElement, ["FilterPresets"]);
      (filterPresets ? filterPresets.children.filter((child) => child.tagName === "FilterPreset") : []).forEach((filterReference) => {
        const filterElement = objectIndex[filterReference.attributes.ObjectRef];
        if (!filterElement) return;
        const componentReference = xmlChild(filterElement, "Component");
        const componentElement = componentReference ? objectIndex[componentReference.attributes.ObjectRef] : null;
        if (!componentElement) return;
        // Video components nest their common Component payload one level deep
        // (VideoFilterComponent > Component). Audio components nest it one level deeper still, inside
        // AudioComponent (AudioFilterComponent > AudioComponent > Component); AudioComponent itself
        // has no DisplayName/Params of its own, so resolving only the outer level silently returns an
        // empty component - the tag name is the reliable signal, not a MediaType GUID.
        const isAudio = componentElement.tagName === "AudioFilterComponent";
        const componentPayload = isAudio
          ? xmlChild(xmlChild(componentElement, "AudioComponent"), "Component") || componentElement
          : xmlChild(componentElement, "Component") || componentElement;
        const parameters = [];
        const paramsElement = xmlChild(componentPayload, "Params");
        (paramsElement ? paramsElement.children.filter((child) => child.tagName === "Param") : []).forEach((parameterReference) => {
          const parameterElement = objectIndex[parameterReference.attributes.ObjectRef];
          if (!parameterElement) return;
          // ArbVideoComponentParam (observed on Lumetri Color's curve/LUT/HSL-secondary controls)
          // serializes its value as a separate base64 StartKeyframeValue element rather than the
          // comma-separated StartKeyframe text every other parameter type uses. Reading StartKeyframe
          // on one of these returns nothing, and Number("") coerces to 0 in JS - silently turning a
          // parameter we cannot represent into a wrong static value instead of failing closed. This
          // is marked explicitly instead, so callers can refuse it outright.
          const isArbitrary = parameterElement.tagName === "ArbVideoComponentParam";
          const startKeyframe = xmlText(xmlChild(parameterElement, "StartKeyframe"));
          const startParts = startKeyframe ? startKeyframe.split(",") : [];
          parameters.push({
            index: Number(parameterReference.attributes.Index),
            name: xmlText(xmlChild(parameterElement, "Name")) || null,
            parameterId: xmlText(xmlChild(parameterElement, "ParameterID")) || null,
            controlType: xmlText(xmlChild(parameterElement, "ParameterControlType")) || null,
            timeVarying: xmlText(xmlChild(parameterElement, "IsTimeVarying")) === "true",
            value: isArbitrary ? null : (startParts.length > 1 ? startParts[1].trim() : null),
            startKeyframe,
            keyframes: xmlText(xmlChild(parameterElement, "Keyframes")) || null,
            arbitrary: isArbitrary
          });
        });
        // FilterPreset's own Type (0 = Scale, 1 = Anchor to In Point, 2 = Anchor to Out Point),
        // AnchorInPoint and AnchorOutPoint define how keyframes map onto target clips of any length.
        const rawPresetType = xmlText(xmlChild(filterElement, "Type"));
        const presetType = rawPresetType !== "" && Number.isFinite(Number(rawPresetType)) ? Number(rawPresetType) : 1;
        const anchorInPointTicks = Number(xmlText(xmlChild(filterElement, "AnchorInPoint"))) || 0;
        const anchorOutPointTicks = Number(xmlText(xmlChild(filterElement, "AnchorOutPoint"))) || 0;
        // Premiere serializes one AudioFilterComponent per channel configuration an audio effect
        // instance could run under (mono/stereo/5.1/...), not one per logical application; this is
        // parsed only for diagnostic visibility, since reconstruction collapses these back to one
        // component (see dedupeAudioFilterVariants).
        let audioChannelCount = null;
        if (isAudio) {
          try {
            const parsedChannelConfig = JSON.parse(xmlText(xmlChild(componentElement, "ChannelConfigData")));
            const inputLayout = parsedChannelConfig && Array.isArray(parsedChannelConfig.in) ? parsedChannelConfig.in[0] : null;
            audioChannelCount = inputLayout && Array.isArray(inputLayout.layout) ? inputLayout.layout.length : null;
          } catch (error) { audioChannelCount = null; }
        }
        filters.push({
          matchName: xmlText(xmlChild(filterElement, "FilterMatchName")),
          displayName: xmlText(xmlChild(componentPayload, "DisplayName")),
          mediaType: xmlText(xmlChild(filterElement, "MediaType")),
          // Audio filters have no official match-name-based creation API; AudioFilterFactory
          // resolves by display name, same as the already-tested timeline.applyAudioEffect probe.
          // The matchName captured above is a Premiere-internal identifier, not a usable lookup key.
          isAudio,
          audioChannelCount,
          presetType,
          anchorInPointTicks,
          anchorOutPointTicks,
          // Premiere marks fixed effects that exist on every clip (Motion, Opacity, Time
          // Remapping) with this flag; such a component must be targeted in place rather than
          // created and appended, since it cannot be duplicated and VideoFilterFactory does not
          // produce it. Absent for ordinary filters, where it correctly reads as false.
          intrinsic: xmlText(xmlChild(componentPayload, "Intrinsic")) === "true",
          parameters
        });
      });
      presets.push({
        name: xmlText(xmlPath(element, ["TreeItemBase", "Name"])) || "?",
        category: categoryParts.join(" > "),
        sourceObjectId: element.attributes.ObjectID || null,
        dataObjectId: dataRef.attributes.ObjectRef || null,
        filters
      });
    });
  }
  traverse(rootBin, []);
  return presets;
}

function loadPrfpsetFileIntoCatalog(file, xml) {
  const presets = parsePrfpsetCatalog(xml);
  importedEffectPresetCatalog = { schemaVersion: 1, fileName: file.name, presets };
  const transformPresets = presets.filter((preset) => preset.filters.some((filter) => filter.matchName === "AE.ADBE Geometry2"));
  return {
    fileName: file.name,
    presetCount: presets.length,
    filterCount: presets.reduce((total, preset) => total + preset.filters.length, 0),
    transformPresetCount: transformPresets.length,
    transformPresets: transformPresets.slice(0, 200).map((preset) => ({
      name: preset.name,
      category: preset.category,
      transformParameterCount: preset.filters.find((filter) => filter.matchName === "AE.ADBE Geometry2").parameters.length
    })),
    truncated: transformPresets.length > 200,
    catalogStorage: "in-memory, re-read on plugin load from a stored persistent token",
    mutation: "none"
  };
}

async function importPrfpsetCatalog() {
  const { localFileSystem } = require("uxp").storage;
  const file = await localFileSystem.getFileForOpening({ types: ["prfpset"] });
  if (!file) throw new Error("No .prfpset file was selected.");
  const xml = await file.read();
  const result = loadPrfpsetFileIntoCatalog(file, xml);
  try {
    const token = await localFileSystem.createPersistentToken(file);
    localStorage.setItem(PRESET_CATALOG_TOKEN_KEY, token);
    result.persistentTokenStored = true;
  } catch (error) {
    // Not fatal: the catalog is already loaded for this session, only the next-session
    // auto-restore is affected. Surfaced in the result rather than thrown.
    result.persistentTokenStored = false;
    result.persistentTokenError = error && error.message ? error.message : String(error);
  }
  return result;
}

// Runs from entrypoints.plugin.create() so a previously imported catalog survives a plugin
// reload without asking the user to re-pick the file. Best-effort: any failure (revoked
// permission, moved/deleted file, no token stored yet) just leaves the catalog unset, exactly
// as if importPrfpsetCatalog() had never been called - existing preset actions already fail
// closed with "Import a .prfpset catalog first." in that case.
async function restoreImportedPresetCatalogFromToken() {
  const token = localStorage.getItem(PRESET_CATALOG_TOKEN_KEY);
  if (!token) return { restored: false, reason: "no-stored-token" };
  try {
    const { localFileSystem } = require("uxp").storage;
    const file = await localFileSystem.getEntryForPersistentToken(token);
    const xml = await file.read();
    loadPrfpsetFileIntoCatalog(file, xml);
    return { restored: true, fileName: file.name, presetCount: importedEffectPresetCatalog.presets.length };
  } catch (error) {
    localStorage.removeItem(PRESET_CATALOG_TOKEN_KEY);
    return { restored: false, reason: error && error.message ? error.message : String(error) };
  }
}

// Registered as the catalog.effectPresets.read handler. Only name/category, not the full
// filters/parameters detail: timeline.applyImportedEffectPreset (execute()) already sends just
// {name, category} and re-resolves against this same in-memory catalog itself
// (findImportedEffectPresets) - the companion never needs the deep structure to dispatch a click,
// only enough to list one.
async function readEffectPresetCatalog() {
  if (!importedEffectPresetCatalog) return { available: false, presets: [] };
  return {
    available: true,
    fileName: importedEffectPresetCatalog.fileName || null,
    presets: importedEffectPresetCatalog.presets.map((preset) => ({ name: preset.name, category: preset.category }))
  };
}

// Registered as catalog.effectPresets.readFromPath - the companion already knows exactly where
// the user's .prfpset lives (it globs Documents/Adobe/Premiere Pro/*/Profile-*/ itself, mirroring
// the stable CEP product's own bridge.js::findPresetFile(), no plugin-side directory listing
// needed) and hands this the absolute path directly. Requires "fullAccess" in manifest.json's
// localFileSystem permission - granted once at install time, unlike importPrfpsetCatalog's native
// file picker below, which still exists as a manual fallback if this path ever doesn't resolve
// (a non-default install location, for instance).
async function readPrfpsetFileAtPath(action) {
  const rawPath = typeof action.payload.path === "string" ? action.payload.path.trim() : "";
  if (!rawPath) throw new Error("A .prfpset file path is required.");
  const { localFileSystem } = require("uxp").storage;
  // The file:/ URL scheme wants forward slashes even for a Windows path (file:/C:/Users/...).
  const file = await localFileSystem.getEntryWithUrl("file:/" + rawPath.replace(/\\/g, "/"));
  const xml = await file.read();
  loadPrfpsetFileIntoCatalog(file, xml);
  return readEffectPresetCatalog();
}

function findImportedEffectPresets(name, category) {
  const requestedName = String(name || "").trim();
  const requestedCategory = String(category || "").trim().replace(/^Presets\s*>\s*/i, "");
  if (!requestedName) throw new Error("Preset name is required.");
  const named = importedEffectPresetCatalog.presets.filter((preset) => preset.name.toLocaleLowerCase() === requestedName.toLocaleLowerCase());
  const matches = requestedCategory
    ? named.filter((preset) => preset.category.toLocaleLowerCase() === requestedCategory.toLocaleLowerCase())
    : named;
  return { requestedName, requestedCategory, named, matches };
}

function resolveUniqueImportedEffectPreset(name, category) {
  const result = findImportedEffectPresets(name, category);
  if (result.matches.length !== 1) {
    const candidates = result.matches.length ? result.matches : result.named;
    const categories = candidates.slice(0, 20).map((preset) => preset.category || "(root)").join("; ");
    throw new Error(`Expected one imported preset match, found ${result.matches.length}.${categories ? ` Candidate categories: ${categories}` : ""}`);
  }
  return { ...result, preset: result.matches[0] };
}

function parsePrfpsetValue(rawValue, controlType) {
  const raw = String(rawValue == null ? "" : rawValue).trim();
  if (String(controlType) === "6" && raw.includes(":")) {
    const coordinates = raw.split(":").map(Number);
    if (coordinates.length === 2 && coordinates.every(Number.isFinite)) return { type: "point", value: coordinates };
  }
  if (raw === "true" || raw === "false") return { type: "boolean", value: raw === "true" };
  const numeric = Number(raw);
  if (Number.isFinite(numeric)) return { type: "number", value: numeric };
  throw new Error(`Unsupported .prfpset value '${raw}' for control type ${controlType}.`);
}

function parsePrfpsetKeyframes(parameter) {
  return String(parameter.keyframes || "").split(";").filter(Boolean).map((record) => {
    const parts = record.split(",");
    return { ticks: Number(parts[0]), value: parsePrfpsetValue(parts[1], parameter.controlType), parts };
  });
}

function parsePrfpsetStaticHostValue(parameter) {
  // Safety net: every caller should already have rejected an arbitrary parameter with fuller
  // context, but a missing value must never silently coerce to a number here (see parsePrfpsetCatalog).
  if (parameter.arbitrary) throw new Error(`Parameter ${parameter.index} (${parameter.name || "unnamed"}) is stored as opaque/arbitrary data with no official value or write path.`);
  if (String(parameter.controlType) !== "5") return createHostValue(parsePrfpsetValue(parameter.value, parameter.controlType));
  let decimal = String(parameter.value || "").replace(/^0+/, "") || "0";
  if (!/^\d+$/.test(decimal)) throw new Error(`Invalid packed .prfpset Color '${decimal}'.`);
  const wordsLowToHigh = [];
  for (let wordIndex = 0; wordIndex < 4; wordIndex += 1) {
    let quotient = "";
    let remainder = 0;
    for (const digit of decimal) {
      const current = (remainder * 10) + Number(digit);
      const quotientDigit = Math.floor(current / 65536);
      remainder = current % 65536;
      if (quotient || quotientDigit) quotient += String(quotientDigit);
    }
    wordsLowToHigh.push(remainder);
    decimal = quotient || "0";
  }
  if (decimal !== "0") throw new Error("Packed .prfpset Color exceeds 64 bits.");
  const [blueWord, greenWord, redWord, alphaWord] = wordsLowToHigh;
  const normalize = (word) => Math.max(0, Math.min(1, word / 65280));
  const color = new premiere.Color();
  color.red = normalize(redWord);
  color.green = normalize(greenWord);
  color.blue = normalize(blueWord);
  color.alpha = normalize(alphaWord);
  return color;
}

// Premiere serializes each .prfpset keyframe as 14 comma-separated fields. Fields 4-7 carry the
// temporal ease as After Effects speed/influence pairs; fields 8-9 carry the interpolation codes
// already validated against the host runtime (Bezier=5, Hold=4); fields 10-13 carry the spatial
// path tangents, which are independent of the temporal ease and are left to linear interpolation.
function parsePrfpsetKeyframeEase(parts) {
  const field = (index) => {
    const value = Number(parts[index]);
    return Number.isFinite(value) ? value : 0;
  };
  // Scalar records carry only the first 8 fields; the interpolation codes and spatial tangents are
  // present on Point records alone. Report the codes as absent rather than as a zero that would
  // read as Linear.
  const optionalField = (index) => {
    if (index >= parts.length) return null;
    const value = Number(parts[index]);
    return Number.isFinite(value) ? value : null;
  };
  return {
    incomingSpeed: field(4),
    incomingInfluence: field(5),
    outgoingSpeed: field(6),
    outgoingInfluence: field(7),
    outgoingInterpolationCode: optionalField(8),
    incomingInterpolationCode: optionalField(9)
  };
}

// Speed/influence pairs map onto cubic controls with the same relations Adobe's own After Effects
// exporters use: influence is the horizontal handle fraction, and speed relative to the segment's
// average speed is the vertical one. Zero influence with zero speed degenerates to linear, and a
// speed above the average pushes a control past 1 so overshoot survives the conversion.
//
// A real host comparison (captureTransformCurveReference vs. this reconstruction, "Slide In Up")
// found the reconstructed curve overshooting far past a keyframe value the real curve never crosses
// at all - traced to raw outgoingSpeed/incomingSpeed producing a bezier y-control an order of
// magnitude too large. The ratio between the reconstructed and real peak velocity in that case was
// within 1% of the sequence's own frame rate (60fps), which is what raw .prfpset speed fields turned
// out to actually be scaled by - per-FRAME, not per-second, despite averageSpeed here (measured
// from real tick deltas) being genuinely per-second. Dividing the raw speed by fps before taking the
// ratio against averageSpeed corrects the units mismatch and was confirmed to reduce the "Slide In
// Up" case's worst-sample error from 0.94 to 0.66 (normalized position units).
//
// KNOWN REMAINING LIMITATION, confirmed against the same real capture, not yet solved: "Slide In
// Up"'s Position keyframe has 100% outgoing/incoming influence on both sides (x1=1, x2=0 after
// clamping) - an extreme, uncommon ease setting. That specific x-envelope bunches most of the
// bezier parameter t range toward its x=0.5 inflection, so the eased value stays near-constant for
// a wide span of requested progress before changing rapidly - not what the real curve does. This
// wasn't a wrong-root bisection bug (the x(t) curve is still monotonic here, confirmed by hand);
// it's the simplified speed/influence model itself not matching whatever additional correction
// Adobe's own (undocumented, proprietary) conversion applies for extreme influence values. Fixing
// this fully would need many more real capture/compare data points across different speed/influence
// combinations to empirically derive that correction - not attempted here after this one data point
// showed the fps fix alone doesn't fully resolve it.
function derivePrfpsetTemporalCurve(sourceKeys, measureDistance, fps) {
  const first = sourceKeys[0];
  const second = sourceKeys[1];
  const durationSeconds = (second.ticks - first.ticks) / 254016000000;
  const startEase = parsePrfpsetKeyframeEase(first.parts);
  const endEase = parsePrfpsetKeyframeEase(second.parts);
  const distance = measureDistance(first.value.value, second.value.value);
  const averageSpeed = durationSeconds > 0 ? distance / durationSeconds : 0;
  const framesPerSecond = fps > 0 ? fps : 1;
  // Speed keeps its sign against a signed average: a keyframe reached while travelling opposite to
  // the segment's overall direction has overshot its own value and is on the way back, which pushes
  // the control point outside 0..1. Taking magnitudes here would fold that overshoot the wrong way.
  const speedRatio = (speedPerFrame) => {
    const speedPerSecond = speedPerFrame / framesPerSecond;
    return Math.abs(averageSpeed) > 1e-12 ? speedPerSecond / averageSpeed : 0;
  };
  const x1 = Math.max(0, Math.min(1, startEase.outgoingInfluence));
  const x2 = Math.max(0, Math.min(1, 1 - endEase.incomingInfluence));
  return {
    x1,
    y1: x1 * speedRatio(startEase.outgoingSpeed),
    x2,
    y2: 1 - ((1 - x2) * speedRatio(endEase.incomingSpeed)),
    durationSeconds,
    averageSpeed,
    outgoingSpeed: startEase.outgoingSpeed,
    outgoingInfluence: startEase.outgoingInfluence,
    incomingSpeed: endEase.incomingSpeed,
    incomingInfluence: endEase.incomingInfluence,
    outgoingInterpolationCode: startEase.outgoingInterpolationCode,
    incomingInterpolationCode: endEase.incomingInterpolationCode,
    model: "prfpset-speed-influence-per-frame"
  };
}

function pointDistance(start, end) {
  return Math.sqrt(end.reduce((sum, value, index) => sum + ((value - start[index]) * (value - start[index])), 0));
}

function derivePrfpsetPointCurve(sourceKeys, fps) {
  return derivePrfpsetTemporalCurve(sourceKeys, pointDistance, fps);
}

// Fields 10-13 hold the motion-path handles as offsets from their own keyframe's value. Premiere
// stores collinear default handles for a straight move, so arc-length traversal of this cubic
// reduces to plain linear interpolation there and only bends where the preset really curves.
function derivePrfpsetSpatialPath(sourceKeys) {
  const start = sourceKeys[0].value.value;
  const end = sourceKeys[1].value.value;
  const tangent = (parts, offset) => start.map((_, index) => {
    const value = Number(parts[offset + index]);
    return Number.isFinite(value) ? value : 0;
  });
  const outgoing = tangent(sourceKeys[0].parts, 12);
  const incoming = tangent(sourceKeys[1].parts, 10);
  return {
    p0: start,
    p1: start.map((value, index) => value + outgoing[index]),
    p2: end.map((value, index) => value + incoming[index]),
    p3: end
  };
}

function evaluateCubicPoint(path, t) {
  const inverse = 1 - t;
  const a = inverse * inverse * inverse;
  const b = 3 * inverse * inverse * t;
  const c = 3 * inverse * t * t;
  const d = t * t * t;
  return path.p0.map((_, index) =>
    (a * path.p0[index]) + (b * path.p1[index]) + (c * path.p2[index]) + (d * path.p3[index]));
}

// Temporal easing yields distance travelled along the path, not the cubic's own parameter, so the
// path is walked by arc length. Values outside 0..1 come from overshoot and extrapolate along the
// nearest end tangent rather than being clamped, which would silently discard the overshoot.
function samplePathAtArcFraction(path, fraction) {
  // 1024 chords hold this table's own contribution near 1e-6, an order below the residual actually
  // measured against the host, so the traversal is not the limiting factor in a comparison.
  const steps = 1024;
  const points = [];
  for (let step = 0; step <= steps; step += 1) points.push(evaluateCubicPoint(path, step / steps));
  const cumulative = [0];
  for (let step = 1; step <= steps; step += 1) {
    cumulative.push(cumulative[step - 1] + pointDistance(points[step - 1], points[step]));
  }
  const total = cumulative[steps];
  if (!(total > 1e-12)) return path.p3.slice();
  const extrapolate = (from, to, scale) => from.map((value, index) => value + ((to[index] - value) * scale));
  if (fraction < 0) return extrapolate(points[0], points[1], (fraction * total) / Math.max(1e-12, cumulative[1]));
  if (fraction > 1) {
    const tailLength = Math.max(1e-12, total - cumulative[steps - 1]);
    return extrapolate(points[steps - 1], points[steps], ((fraction - 1) * total + tailLength) / tailLength);
  }
  const target = fraction * total;
  for (let step = 1; step <= steps; step += 1) {
    if (cumulative[step] >= target) {
      const span = cumulative[step] - cumulative[step - 1];
      return extrapolate(points[step - 1], points[step], span > 1e-12 ? (target - cumulative[step - 1]) / span : 0);
    }
  }
  return points[steps].slice();
}

function importedPointAtProgress(sourceKeys, curve, progress) {
  const eased = cubicBezierProgress(progress, curve.x1, curve.y1, curve.x2, curve.y2);
  return samplePathAtArcFraction(derivePrfpsetSpatialPath(sourceKeys), eased);
}

// A Hold keyframe (outgoingInterpolationCode 4) is a step function, not a curve: the value stays
// at the segment's starting keyframe for the whole segment and only jumps to the ending keyframe's
// value at the exact next keyframe time. parsePrfpsetKeyframeEase already captured this code, but
// neither sampling function below branched on it before - every segment was bezier/linear-eased
// regardless, silently smoothing what should have snapped, matching a real "curve reconstructed
// incorrectly" preset report.
function isHoldOutgoing(segmentStartKey) {
  return parsePrfpsetKeyframeEase(segmentStartKey.parts).outgoingInterpolationCode === 4;
}

function sampleImportedPointCurve(sourceKeys, offsetSeconds, fps) {
  const originTicks = sourceKeys[0].ticks;
  const requestedTicks = originTicks + (Math.max(0, offsetSeconds) * 254016000000);
  let segmentIndex = sourceKeys.length - 2;
  for (let index = 0; index < sourceKeys.length - 1; index += 1) {
    if (requestedTicks <= sourceKeys[index + 1].ticks) { segmentIndex = index; break; }
  }
  const segmentKeys = [sourceKeys[segmentIndex], sourceKeys[segmentIndex + 1]];
  if (isHoldOutgoing(segmentKeys[0])) {
    const holdValue = requestedTicks >= segmentKeys[1].ticks ? segmentKeys[1].value.value : segmentKeys[0].value.value;
    return { value: holdValue, segmentIndex, segmentProgress: requestedTicks >= segmentKeys[1].ticks ? 1 : 0, curve: null, hold: true };
  }
  const curve = derivePrfpsetPointCurve(segmentKeys, fps);
  const segmentTicks = segmentKeys[1].ticks - segmentKeys[0].ticks;
  const progress = segmentTicks > 0 ? Math.max(0, Math.min(1, (requestedTicks - segmentKeys[0].ticks) / segmentTicks)) : 0;
  return { value: importedPointAtProgress(segmentKeys, curve, progress), segmentIndex, segmentProgress: progress, curve };
}

// Scalars carry a signed delta so the ratio above keeps its meaning in both directions. Point
// parameters instead measure distance along the path, which is unsigned by construction.
function derivePrfpsetScalarCurve(sourceKeys, fps) {
  return derivePrfpsetTemporalCurve(sourceKeys, (start, end) => end - start, fps);
}

function sampleImportedScalarCurve(sourceKeys, offsetSeconds, fps) {
  const originTicks = sourceKeys[0].ticks;
  const requestedTicks = originTicks + (Math.max(0, offsetSeconds) * 254016000000);
  let segmentIndex = sourceKeys.length - 2;
  for (let index = 0; index < sourceKeys.length - 1; index += 1) {
    if (requestedTicks <= sourceKeys[index + 1].ticks) { segmentIndex = index; break; }
  }
  const segmentKeys = [sourceKeys[segmentIndex], sourceKeys[segmentIndex + 1]];
  if (isHoldOutgoing(segmentKeys[0])) {
    const holdValue = requestedTicks >= segmentKeys[1].ticks ? segmentKeys[1].value.value : segmentKeys[0].value.value;
    return { value: holdValue, segmentIndex, segmentProgress: requestedTicks >= segmentKeys[1].ticks ? 1 : 0, curve: null, hold: true };
  }
  const curve = derivePrfpsetScalarCurve(segmentKeys, fps);
  const segmentTicks = segmentKeys[1].ticks - segmentKeys[0].ticks;
  const progress = segmentTicks > 0 ? Math.max(0, Math.min(1, (requestedTicks - segmentKeys[0].ticks) / segmentTicks)) : 0;
  const eased = cubicBezierProgress(progress, curve.x1, curve.y1, curve.x2, curve.y2);
  return {
    value: segmentKeys[0].value.value + ((segmentKeys[1].value.value - segmentKeys[0].value.value) * eased),
    segmentIndex,
    segmentProgress: progress,
    curve
  };
}

async function applyAudioEffectToSelection(action) {
  const requestedDisplayName = typeof action.payload.displayName === "string"
    ? action.payload.displayName.trim()
    : "";
  if (!requestedDisplayName) throw new Error("An audio-effect display name is required.");

  const availableDisplayNames = await premiere.AudioFilterFactory.getDisplayNames();
  const displayName = availableDisplayNames.find((candidate) => candidate === requestedDisplayName);
  if (!displayName) throw new Error("Audio-effect display name was not found in the official runtime catalog.");

  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("Open a project before applying an audio effect.");
  const sequence = await project.getActiveSequence();
  if (!sequence) throw new Error("Open a sequence before applying an audio effect.");

  const selection = await sequence.getSelection();
  const selectedItems = selection ? await selection.getTrackItems() : [];
  const audioMediaTypes = new Set();
  const audioTrackCount = await sequence.getAudioTrackCount();
  for (let trackIndex = 0; trackIndex < audioTrackCount; trackIndex += 1) {
    const audioTrack = await sequence.getAudioTrack(trackIndex);
    audioMediaTypes.add(guidToString(await audioTrack.getMediaType()));
  }
  const selectedItemsWithMediaType = await Promise.all(
    (Array.isArray(selectedItems) ? selectedItems : []).map(async (item) => ({
      item,
      mediaType: guidToString(await item.getMediaType())
    }))
  );
  const selectedAudioClips = selectedItemsWithMediaType
    .filter((entry) => audioMediaTypes.has(entry.mediaType))
    .map((entry) => entry.item);
  if (selectedAudioClips.length === 0) {
    throw new Error("Select at least one audio clip in the Timeline.");
  }

  const componentChains = await Promise.all(selectedAudioClips.map((item) => item.getComponentChain()));
  const componentCountsBefore = await Promise.all(componentChains.map((chain) => chain.getComponentCount()));
  const components = await Promise.all(
    selectedAudioClips.map((item) =>
      premiere.AudioFilterFactory.createComponentByDisplayName(displayName, item)
    )
  );

  let transactionSucceeded = false;
  project.lockedAccess(() => {
    const actions = componentChains.map((chain, index) => chain.createAppendComponentAction(components[index]));
    transactionSucceeded = project.executeTransaction((compoundAction) => {
      actions.forEach((itemAction) => compoundAction.addAction(itemAction));
    }, `FX.palette: Apply audio effect ${displayName}`);
  });

  if (!transactionSucceeded) throw new Error("Premiere rejected the audio-effect transaction.");

  // An effect created through AudioFilterFactory arrives with every parameter keyframe-enabled (46 of 46
  // on the Parametric Equalizer), where applying the same effect from the Effects panel leaves none.
  // With the stopwatches on, scrubbing while adjusting it keeps creating keyframes by accident, so they
  // are switched off. The created component cannot be asked for its parameters until it is in the
  // chain (getParamCount is not there yet), so this reads the inserted one back and is a second step.
  // A failure here leaves the effect applied: it is reported, not thrown.
  const keyframedParams = [];
  try {
    for (let index = 0; index < componentChains.length; index += 1) {
      const inserted = await componentChains[index].getComponentAtIndex(componentCountsBefore[index]);
      const paramCount = await inserted.getParamCount();
      for (let paramIndex = 0; paramIndex < paramCount; paramIndex += 1) {
        const param = await inserted.getParam(paramIndex);
        if (typeof param.isTimeVarying === "function" && await param.isTimeVarying()) keyframedParams.push(param);
      }
    }
  } catch (error) {
    keyframedParams.length = 0;
  }
  let keyframingTurnedOff = 0;
  if (keyframedParams.length > 0) {
    let keyframingSucceeded = false;
    project.lockedAccess(() => {
      keyframingSucceeded = project.executeTransaction((compoundAction) => {
        keyframedParams.forEach((param) => compoundAction.addAction(param.createSetTimeVaryingAction(false)));
      }, `FX.palette: Turn off keyframing on ${displayName}`);
    });
    if (keyframingSucceeded) {
      // Read them back: a few parameters stay on whatever is asked (9 of the Parametric Equalizer's 46
      // on the host this was probed on). Those are not in the Effect Controls list at all (they are
      // hidden parameters, the high/low-pass controls among them), so nothing can be keyframed on them
      // by scrubbing; writing their value back with keyframing off was tried and changes nothing.
      for (const param of keyframedParams) {
        if (!(await param.isTimeVarying())) keyframingTurnedOff += 1;
      }
    }
  }
  const verification = await Promise.all(componentChains.map(async (chain, index) => {
    try {
      const componentCountAfter = await chain.getComponentCount();
      const expectedComponentIndex = componentCountsBefore[index];
      const insertedComponent = componentCountAfter > expectedComponentIndex
        ? await chain.getComponentAtIndex(expectedComponentIndex)
        : null;
      const verifiedMatchName = insertedComponent && typeof insertedComponent.getMatchName === "function"
        ? await insertedComponent.getMatchName()
        : null;
      const verifiedDisplayName = insertedComponent && typeof insertedComponent.getDisplayName === "function"
        ? await insertedComponent.getDisplayName()
        : null;

      return {
        clipName: typeof selectedAudioClips[index].getName === "function"
          ? await selectedAudioClips[index].getName()
          : null,
        componentCountBefore: componentCountsBefore[index],
        componentCountAfter,
        expectedComponentIndex,
        appended: componentCountAfter === componentCountsBefore[index] + 1,
        requestedDisplayName: displayName,
        verifiedDisplayName,
        verifiedMatchName,
        identityMatchesRequest: verifiedDisplayName === displayName
      };
    } catch (error) {
      return {
        requestedDisplayName: displayName,
        verified: false,
        error: error && error.message ? error.message : String(error)
      };
    }
  }));

  return {
    affectedItemCount: selectedAudioClips.length,
    displayName,
    verificationSucceeded: verification.every((item) => item.appended === true && item.identityMatchesRequest === true),
    verification,
    keyframingTurnedOff,
    keyframingLeftOn: keyframedParams.length - keyframingTurnedOff,
    undoable: true
  };
}

async function countVideoTransitions(sequence) {
  let count = 0;
  const videoTrackCount = await sequence.getVideoTrackCount();
  for (let trackIndex = 0; trackIndex < videoTrackCount; trackIndex += 1) {
    const videoTrack = await sequence.getVideoTrack(trackIndex);
    const transitions = await videoTrack.getTrackItems(premiere.Constants.TrackItemType.TRANSITION, false);
    count += Array.isArray(transitions) ? transitions.length : 0;
  }
  return count;
}

async function applyVideoTransitionToSelection(action) {
  const requestedMatchName = typeof action.payload.matchName === "string"
    ? action.payload.matchName.trim()
    : "";
  const rawPosition = typeof action.payload.position === "string"
    ? action.payload.position.trim().toUpperCase()
    : "START";
  const position = rawPosition === "END" || rawPosition === "BOTH" ? rawPosition : "START";
  const edges = position === "BOTH" ? [true, false] : [position === "START"];
  if (!requestedMatchName) throw new Error("A video-transition match name is required.");

  const availableMatchNames = await premiere.TransitionFactory.getVideoTransitionMatchNames();
  const matchName = availableMatchNames.find((candidate) => candidate === requestedMatchName);
  if (!matchName) throw new Error("Video-transition match name was not found in the official runtime catalog.");

  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("Open a project before applying a video transition.");
  const sequence = await project.getActiveSequence();
  if (!sequence) throw new Error("Open a sequence before applying a video transition.");

  const selection = await sequence.getSelection();
  const selectedItems = selection ? await selection.getTrackItems() : [];
  const videoMediaTypes = new Set();
  const videoTrackCount = await sequence.getVideoTrackCount();
  for (let trackIndex = 0; trackIndex < videoTrackCount; trackIndex += 1) {
    const videoTrack = await sequence.getVideoTrack(trackIndex);
    videoMediaTypes.add(guidToString(await videoTrack.getMediaType()));
  }
  const selectedItemsWithMediaType = await Promise.all(
    (Array.isArray(selectedItems) ? selectedItems : []).map(async (item) => ({
      item,
      mediaType: guidToString(await item.getMediaType())
    }))
  );
  const selectedVideoClips = selectedItemsWithMediaType
    .filter((entry) => videoMediaTypes.has(entry.mediaType))
    .map((entry) => entry.item);
  if (selectedVideoClips.length === 0) throw new Error("Select at least one video clip in the Timeline.");

  const transitionCountBefore = await countVideoTransitions(sequence);
  const operations = [];
  for (const clip of selectedVideoClips) {
    for (const applyToStart of edges) {
      operations.push({ clip, applyToStart });
    }
  }
  const transitions = await Promise.all(
    operations.map(() => premiere.TransitionFactory.createVideoTransition(matchName))
  );
  const options = operations.map(({ applyToStart }) => {
    const transitionOptions = premiere.AddTransitionOptions();
    transitionOptions.setApplyToStart(applyToStart);
    return transitionOptions;
  });

  let transactionSucceeded = false;
  project.lockedAccess(() => {
    const actions = operations.map(({ clip }, index) =>
      clip.createAddVideoTransitionAction(transitions[index], options[index])
    );
    transactionSucceeded = project.executeTransaction((compoundAction) => {
      actions.forEach((itemAction) => compoundAction.addAction(itemAction));
    }, `FX.palette: Apply video transition ${matchName}`);
  });

  if (!transactionSucceeded) throw new Error("Premiere rejected the video-transition transaction.");
  const transitionCountAfter = await countVideoTransitions(sequence);
  return {
    affectedItemCount: selectedVideoClips.length,
    matchName,
    position,
    appliedEdgeCount: edges.length,
    transitionCountBefore,
    transitionCountAfter,
    transitionCountDelta: transitionCountAfter - transitionCountBefore,
    verificationSucceeded: transitionCountAfter > transitionCountBefore,
    identityVerification: "visual-only",
    identityReason: "The official VideoTransition class exposes no methods or properties.",
    hostDefaultDurationAndAlignment: true,
    undoable: true
  };
}

async function findDirectChildBin(folderItem, name) {
  const children = await folderItem.getItems();
  for (const child of Array.isArray(children) ? children : []) {
    if ((child.name || "") !== name) continue;
    try {
      return premiere.FolderItem.cast(child);
    } catch (error) {
      // Same name, but not a folder - keep looking rather than treat it as a match.
    }
  }
  return null;
}

// CEP's _ensureNestedSequencesBin/_organizeNestSequenceObject (host.jsx) always filed a newly
// created Nest into a project bin, creating it on first use. UXP has no single call for this -
// FolderItem.createBinAction/createMoveItemAction are separate Actions, so this is its own
// find-or-create-then-move transaction rather than part of the nest-creation transaction itself.
//
// createMoveItemAction's exact calling convention is undocumented beyond its parameter list, and
// a first attempt (called on the item's own current parent bin) reported success but moved
// nothing. The official AdobeDocs/uxp-premiere-pro-samples reference panel (projectPanel.ts,
// moveItem()) always calls it on the project's rootItem regardless of the item's actual current
// location, with the destination explicitly re-cast via FolderItem.cast() - both details this
// function now matches exactly rather than the plausible-looking assumption that failed silently.
async function ensureBin(project, binName) {
  const rootItem = await project.getRootItem();
  let targetBin = await findDirectChildBin(rootItem, binName);
  let binCreated = false;
  if (!targetBin) {
    let createTransactionSucceeded = false;
    project.lockedAccess(() => {
      const createAction = rootItem.createBinAction(binName, false);
      createTransactionSucceeded = project.executeTransaction((compoundAction) => {
        compoundAction.addAction(createAction);
      }, `FX.palette: Create ${binName} bin`);
    });
    if (!createTransactionSucceeded) throw new Error(`Premiere rejected creating the "${binName}" bin.`);
    targetBin = await findDirectChildBin(rootItem, binName);
    if (!targetBin) throw new Error(`Premiere created the "${binName}" bin but it could not be found afterward.`);
    binCreated = true;
  }
  return { targetBin, binCreated };
}

async function ensureBinAndMoveProjectItem(project, projectItem, binName) {
  const rootItem = await project.getRootItem();
  const { targetBin, binCreated } = await ensureBin(project, binName);

  let moveTransactionSucceeded = false;
  project.lockedAccess(() => {
    const moveAction = rootItem.createMoveItemAction(projectItem, premiere.FolderItem.cast(targetBin));
    moveTransactionSucceeded = project.executeTransaction((compoundAction) => {
      compoundAction.addAction(moveAction);
    }, `FX.palette: Move ${projectItem.name || "Nest"} into ${binName}`);
  });
  if (!moveTransactionSucceeded) throw new Error(`Premiere rejected moving the Nest into the "${binName}" bin.`);
  return { binName, binCreated, moveTransactionSucceeded };
}

// The clips on the active sequence's tracks that are instances of one project item (a Nest as it sits
// on the timeline). The audio and the video of a nest are separate clips.
async function findInstancesOfProjectItem(sequence, projectItemId) {
  const found = [];
  const scan = async (track) => {
    const items = await track.getTrackItems(premiere.Constants.TrackItemType.CLIP, false);
    for (const item of Array.isArray(items) ? items : []) {
      const linked = await item.getProjectItem();
      if (linked && await linked.getId() === projectItemId) found.push(item);
    }
  };
  const videoTrackCount = await sequence.getVideoTrackCount();
  for (let index = 0; index < videoTrackCount; index += 1) await scan(await sequence.getVideoTrack(index));
  const audioTrackCount = await sequence.getAudioTrackCount();
  for (let index = 0; index < audioTrackCount; index += 1) await scan(await sequence.getAudioTrack(index));
  return found;
}

// Native Nest is Premiere's own Nest command, driven by the companion as a keystroke plus typing the
// name into Premiere's dialog. Premiere then leaves the new sequence wherever it likes. The companion
// snapshots project.sequences (diagnostics.read) before sending the keystroke and calls this
// afterwards, every ~750 ms, until the new sequence shows up; it is then renamed if the dialog
// typing did not take, and filed into the bin - the same end state timeline.createNest produces,
// and what the CEP product's watchNativeNest/organizeCreatedNest did. found:false is not an error:
// it just means Premiere has not created the sequence yet (or the user cancelled the dialog).
async function organizeNativeNest(action) {
  const baseline = new Set(
    (Array.isArray(action.payload.baselineSequenceGuids) ? action.payload.baselineSequenceGuids : []).map(String)
  );
  const requestedName = typeof action.payload.name === "string" ? action.payload.name.trim() : "";
  const binName = typeof action.payload.binName === "string" && action.payload.binName.trim()
    ? action.payload.binName.trim()
    : "Nested Clips";
  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("No active project.");
  const sequences = await project.getSequences();
  const created = (Array.isArray(sequences) ? sequences : []).filter((entry) => !baseline.has(guidToString(entry.guid)));
  if (created.length === 0) return { found: false };

  const sequence = created[created.length - 1];
  const projectItem = await sequence.getProjectItem();
  if (!projectItem) throw new Error("Premiere did not return the Nest project item.");
  const nameBefore = sequence.name || projectItem.name || "";
  // The clips of the nest on the timeline take their name when they are created, so renaming the
  // sequence leaves them with what Premiere's dialog got: its default, or whatever was typed (with Caps
  // Lock on, that came out case-inverted). They are renamed together with the sequence, in the one
  // transaction so it stays one Undo step, with any characters.
  let staleInstances = [];
  if (requestedName) {
    try {
      const activeSequence = await project.getActiveSequence();
      const instances = activeSequence ? await findInstancesOfProjectItem(activeSequence, await projectItem.getId()) : [];
      for (const instance of instances) {
        if (await instance.getName() !== requestedName) staleInstances.push(instance);
      }
    } catch (error) {
      staleInstances = [];   // the nest exists and gets its name; its clips keep the one they were created with
    }
  }
  let renameTransactionSucceeded = null;
  const sequenceNeedsName = requestedName && requestedName !== nameBefore;
  if (sequenceNeedsName || staleInstances.length > 0) {
    project.lockedAccess(() => {
      const actions = [];
      if (sequenceNeedsName) actions.push(projectItem.createSetNameAction(requestedName));
      staleInstances.forEach((instance) => actions.push(instance.createSetNameAction(requestedName)));
      renameTransactionSucceeded = project.executeTransaction((compoundAction) => {
        actions.forEach((action) => compoundAction.addAction(action));
      }, `FX.palette: Rename Nest to ${requestedName}`);
    });
  }
  const instancesRenamed = renameTransactionSucceeded ? staleInstances.length : 0;
  const binPlacement = await ensureBinAndMoveProjectItem(project, projectItem, binName);
  return {
    found: true,
    instancesRenamed,
    candidateCount: created.length,
    sequence: {
      guid: guidToString(sequence.guid),
      nameBefore,
      nameAfter: renameTransactionSucceeded ? requestedName : nameBefore
    },
    renameTransactionSucceeded,
    binPlacement
  };
}

async function createNestFromSelection(action) {
  const requestedName = typeof action.payload.name === "string" ? action.payload.name.trim() : "";
  if (!requestedName) throw new Error("A Nest name is required.");
  const binName = typeof action.payload.binName === "string" && action.payload.binName.trim()
    ? action.payload.binName.trim()
    : "Nested Clips";

  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("Open a project before creating a Nest.");
  const sourceSequence = await project.getActiveSequence();
  if (!sourceSequence) throw new Error("Open a sequence before creating a Nest.");

  // performNest also returns two live (non-JSON-serializable) object references - strip them
  // here, they can't cross the transport boundary.
  const { createdSequenceObject, insertedInstanceObjects, ...serializable } =
    await performNest(project, sourceSequence, requestedName, binName);
  return serializable;
}

// Extracted from createNestFromSelection's own body (which is now a thin wrapper above, unchanged
// behavior) when a second caller needed the same nest-creation mechanics. That caller - the Motion
// Tracker - has since moved to its own plugin, so this is again reached only through
// createNestFromSelection; the split is kept because it costs nothing and re-deriving nest creation
// from the API docs is exactly what this comment originally existed to prevent.
// Returns the same serializable diagnostic shape createNestFromSelection always returned, PLUS two
// live (non-serializable) object references - `createdSequenceObject` and `insertedInstanceObjects` -
// which that wrapper strips back out before handing the result to the transport (a live Premiere
// object can't cross that boundary).
async function performNest(project, sourceSequence, requestedName, binName) {
  const selection = await sourceSequence.getSelection();
  const selectedItems = selection ? await selection.getTrackItems() : [];
  if (!Array.isArray(selectedItems) || selectedItems.length === 0) {
    throw new Error("Select at least one Timeline clip before creating a Nest.");
  }

  const videoMediaTypes = new Set();
  const audioMediaTypes = new Set();
  const videoTrackCount = await sourceSequence.getVideoTrackCount();
  const audioTrackCount = await sourceSequence.getAudioTrackCount();
  for (let index = 0; index < videoTrackCount; index += 1) {
    videoMediaTypes.add(guidToString(await (await sourceSequence.getVideoTrack(index)).getMediaType()));
  }
  for (let index = 0; index < audioTrackCount; index += 1) {
    audioMediaTypes.add(guidToString(await (await sourceSequence.getAudioTrack(index)).getMediaType()));
  }

  const selectedDetails = await Promise.all(selectedItems.map(async (item) => ({
    item,
    name: typeof item.getName === "function" ? await item.getName() : null,
    mediaType: guidToString(await item.getMediaType()),
    trackIndex: await item.getTrackIndex(),
    startTime: await item.getStartTime()
  })));
  const videoItems = selectedDetails.filter((entry) => videoMediaTypes.has(entry.mediaType));
  const audioItems = selectedDetails.filter((entry) => audioMediaTypes.has(entry.mediaType));
  if (videoItems.length === 0) throw new Error("The first Nest probe requires at least one selected video clip.");

  const earliest = selectedDetails.reduce((current, entry) =>
    !current || entry.startTime.seconds < current.seconds ? entry.startTime : current
  , null);
  const targetVideoTrackIndex = Math.min(...videoItems.map((entry) => entry.trackIndex));
  const targetAudioTrackIndex = audioItems.length > 0
    ? Math.min(...audioItems.map((entry) => entry.trackIndex))
    : 0;
  const sequencesBefore = await project.getSequences();
  const createdSequence = await sourceSequence.createSubsequence(true);
  if (!createdSequence) throw new Error("Premiere did not return the created Nest sequence.");
  const createdProjectItem = await createdSequence.getProjectItem();
  if (!createdProjectItem) throw new Error("Premiere did not return the Nest project item.");

  const sequenceEditor = premiere.SequenceEditor.getEditor(sourceSequence);
  let replacementTransactionSucceeded = false;
  project.lockedAccess(() => {
    const renameAction = createdProjectItem.createSetNameAction(requestedName);
    const removeAction = sequenceEditor.createRemoveItemsAction(
      selection,
      false,
      premiere.Constants.MediaType.ANY,
      false
    );
    const overwriteAction = sequenceEditor.createOverwriteItemAction(
      createdProjectItem,
      earliest,
      targetVideoTrackIndex,
      targetAudioTrackIndex
    );
    replacementTransactionSucceeded = project.executeTransaction((compoundAction) => {
      compoundAction.addAction(renameAction);
      compoundAction.addAction(removeAction);
      compoundAction.addAction(overwriteAction);
    }, `FX.palette: Create Nest ${requestedName}`);
  });

  if (!replacementTransactionSucceeded) {
    throw new Error("Premiere created the subsequence but rejected the Timeline replacement transaction.");
  }

  const createdProjectItemId = await createdProjectItem.getId();
  const insertedInstances = [];
  const collectInsertedInstances = async (track, mediaKind) => {
    const trackItems = await track.getTrackItems(premiere.Constants.TrackItemType.CLIP, false);
    for (const trackItem of trackItems) {
      const startTime = await trackItem.getStartTime();
      if (String(startTime.ticks) !== String(earliest.ticks)) continue;
      const projectItem = await trackItem.getProjectItem();
      if (!projectItem || await projectItem.getId() !== createdProjectItemId) continue;
      insertedInstances.push({ trackItem, mediaKind, nameBefore: await trackItem.getName() });
    }
  };
  await collectInsertedInstances(await sourceSequence.getVideoTrack(targetVideoTrackIndex), "video");
  if (audioItems.length > 0) {
    await collectInsertedInstances(await sourceSequence.getAudioTrack(targetAudioTrackIndex), "audio");
  }

  let instanceRenameTransactionSucceeded = false;
  if (insertedInstances.length > 0) {
    project.lockedAccess(() => {
      const renameActions = insertedInstances.map((entry) => entry.trackItem.createSetNameAction(requestedName));
      instanceRenameTransactionSucceeded = project.executeTransaction((compoundAction) => {
        renameActions.forEach((renameAction) => compoundAction.addAction(renameAction));
      }, `FX.palette: Name Nest instances ${requestedName}`);
    });
  }

  const renamedInstances = await Promise.all(insertedInstances.map(async (entry) => ({
    mediaKind: entry.mediaKind,
    nameBefore: entry.nameBefore,
    nameAfter: await entry.trackItem.getName()
  })));

  const sequencesAfter = await project.getSequences();
  return {
    sourceSequence: { name: sourceSequence.name || null, guid: guidToString(sourceSequence.guid) },
    selectedItemCount: selectedItems.length,
    selectedVideoItemCount: videoItems.length,
    selectedAudioItemCount: audioItems.length,
    selectedItems: selectedDetails.map((entry) => ({
      name: entry.name,
      trackIndex: entry.trackIndex,
      startSeconds: entry.startTime.seconds,
      mediaKind: videoMediaTypes.has(entry.mediaType) ? "video" : "audio"
    })),
    insertion: {
      startSeconds: earliest.seconds,
      startTicks: earliest.ticks,
      videoTrackIndex: targetVideoTrackIndex,
      audioTrackIndex: targetAudioTrackIndex,
      editMode: "overwrite"
    },
    sequenceCountBefore: sequencesBefore.length,
    sequenceCountAfter: sequencesAfter.length,
    sequenceCountDelta: sequencesAfter.length - sequencesBefore.length,
    createdSequence: {
      requestedName,
      sequenceName: createdSequence.name || null,
      projectItemName: createdProjectItem.name || null,
      guid: guidToString(createdSequence.guid),
      projectItemId: createdProjectItemId
    },
    replacementTransactionSucceeded,
    instanceRenameTransactionSucceeded,
    insertedInstanceCount: insertedInstances.length,
    renamedInstances,
    binPlacement: await (async () => {
      // A separate try/catch on purpose: by this point the Nest itself already exists and
      // replaced the selection successfully, so a bin-placement failure (e.g. a name collision
      // Premiere itself rejects) should be reported, not thrown - throwing here would misreport
      // an already-successful Nest creation as a total failure.
      try {
        return await ensureBinAndMoveProjectItem(project, createdProjectItem, binName);
      } catch (error) {
        return { binName, error: error && error.message ? error.message : String(error) };
      }
    })(),
    originalSelectionExpectedRemoved: true,
    nestedItemExpectedInserted: true,
    // Live object references for callers that need to keep working with the result (the Motion
    // Tracker's own Nest-and-normalize step) - see this function's own docstring. Not serializable,
    // stripped by createNestFromSelection's wrapper before anything crosses the transport.
    createdSequenceObject: createdSequence,
    insertedInstanceObjects: insertedInstances,
    undoModelExpected: [
      "Undo move into bin",
      "Undo Timeline instance rename transaction",
      "Undo replacement and ProjectItem rename transaction",
      "Undo subsequence creation"
    ]
  };
}

function readNonNegativeTrackIndex(value, label) {
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 0) {
    throw new Error(`${label} must be a non-negative integer.`);
  }
  return parsed;
}

async function findProjectItemInstancesAtTime(sequence, projectItemId, tickTime) {
  const matches = [];
  const collectTrack = async (track, mediaKind, trackIndex) => {
    const trackItems = await track.getTrackItems(premiere.Constants.TrackItemType.CLIP, false);
    for (const trackItem of trackItems) {
      const startTime = await trackItem.getStartTime();
      if (String(startTime.ticks) !== String(tickTime.ticks)) continue;
      const linkedProjectItem = await trackItem.getProjectItem();
      if (!linkedProjectItem || await linkedProjectItem.getId() !== projectItemId) continue;
      matches.push({
        mediaKind,
        trackIndex,
        name: await trackItem.getName(),
        startSeconds: startTime.seconds,
        startTicks: startTime.ticks
      });
    }
  };

  const videoTrackCount = await sequence.getVideoTrackCount();
  const audioTrackCount = await sequence.getAudioTrackCount();
  for (let index = 0; index < videoTrackCount; index += 1) {
    await collectTrack(await sequence.getVideoTrack(index), "video", index);
  }
  for (let index = 0; index < audioTrackCount; index += 1) {
    await collectTrack(await sequence.getAudioTrack(index), "audio", index);
  }
  return matches;
}

// The companion's catalog identifies a Project item by a full bin path (e.g.
// "\Project.prproj\FX.palette_Assets\Adjustment Layer_1920x1080"), captured by the CEP-era
// exporter this app.py copy still reads. That value is a real, human-visible path through the
// project tree - not an opaque ID - so it can be walked with the same findDirectChildBin() the
// Nest bin-placement work already proved out, rather than relying on any cross-system identifier
// (the "nodeId" field on the same catalog entries is an ExtendScript-only value with no UXP
// counterpart, and was never usable here).
async function findProjectItemByTreePath(project, treePath) {
  const segments = String(treePath || "").split("\\").map((part) => part.trim()).filter(Boolean);
  if (segments.length === 0) return null;
  const itemName = segments[segments.length - 1];
  const binSegments = segments.slice(1, -1); // drop the leading "Project.prproj" segment
  let folder = await project.getRootItem();
  for (const segment of binSegments) {
    const next = await findDirectChildBin(folder, segment);
    if (!next) return null;
    folder = next;
  }
  const children = await folder.getItems();
  return (Array.isArray(children) ? children : []).find((child) => (child.name || "") === itemName) || null;
}

// CEP's host.jsx builds all five generic items from documented ExtendScript/QE-DOM factory calls
// (app.project.newBarsAndTone, qe.project.newColorMatte, etc.), none of which UXP has an equivalent
// for. The template-import trick (_importAdjustmentLayerFromTemplate, host.jsx) ports cleanly since
// Project.importSequences is documented UXP too: the bundled template .prproj carries a
// wrapper-sequence per resolution for bars_and_tone/black_video/transparent_video, mapped by
// generic_item_templates.json (those sequences were batch-built once by a throwaway CEP dev panel,
// removed after; see the sixth slice in TECHNICAL_PLAN.md). Color Matte is deliberately excluded:
// neither CEP nor UXP has any way to set its color after creation, so a template built once could
// never be recolored per use.
const GENERIC_ITEM_TEMPLATES = {
  adjustment_layer: { configKey: "adjustmentLayer", displayLabel: "Adjustment Layer", reusable: true },
  bars_and_tone: { configKey: "barsAndTone", displayLabel: "Bars and Tone", reusable: true },
  black_video: { configKey: "blackVideo", displayLabel: "Black Video", reusable: true },
  transparent_video: { configKey: "transparentVideo", displayLabel: "Transparent Video", reusable: true },
  color_matte: { configKey: null, displayLabel: "Color Matte", reusable: false },
  universal_counting_leader: { configKey: null, displayLabel: "Universal Counting Leader", reusable: true }
};

// Which Timeline track type(s) each generic item actually places a clip on - known statically
// (they're fixed templates, not arbitrary media), unlike a favorite or Project-panel item, which
// could be anything. checkTrackAvailability uses this to avoid asking the companion to create a
// track type an item was never going to use in the first place.
const GENERIC_ITEM_MEDIA_KINDS = {
  adjustment_layer: { video: true, audio: false },
  bars_and_tone: { video: true, audio: true },
  black_video: { video: true, audio: false },
  transparent_video: { video: true, audio: false },
  color_matte: { video: true, audio: false },
  universal_counting_leader: { video: true, audio: true }
};

async function readBundledTemplateJson(relativePath) {
  const { localFileSystem } = require("uxp").storage;
  const pluginFolder = await localFileSystem.getPluginFolder();
  const entry = await pluginFolder.getEntry(relativePath);
  return JSON.parse(await entry.read());
}

async function getBundledTemplateProjectPath() {
  const { localFileSystem } = require("uxp").storage;
  const pluginFolder = await localFileSystem.getPluginFolder();
  const entry = await pluginFolder.getEntry("assets/template_project/template_project.prproj");
  return entry.nativePath;
}

// --- Favorites (host.jsx's FX.palette_Favorites bin, read-only reference) --------------------
//
// The user curates a favorite by opening the bundled template_project.prproj (the same file the
// generic-item templates live in) and dragging media/sequences into a root bin named
// FX.palette_Favorites (legacy alias EffectPalette_Favorites) - optionally in sub-bins, which
// become the favorite's category. UXP has no documented way to inspect an unopened project's bin
// structure, so scanning (unlike importing a specific sequence by id, which importSequences can do
// blind) can only happen while that template project is the one the user currently has open -
// exactly the same guard host.jsx's own getTemplateFavoritesListSafe uses.

const FAVORITES_BIN_NAMES = ["FX.palette_Favorites", "EffectPalette_Favorites"];

// Project.path was observed to come back with Windows' "\\?\" extended-length-path prefix
// (\\?\C:\...) while the plugin's own bundled-file path (localFileSystem/nativePath) does not -
// otherwise byte-identical for the same file. Stripped here so the two are actually comparable.
function normalizePath(value) {
  return String(value || "").trim().toLowerCase().replace(/\//g, "\\").replace(/^\\\\\?\\/, "").replace(/\\+$/, "");
}

async function findFavoritesBin(rootItem) {
  for (const name of FAVORITES_BIN_NAMES) {
    const found = await findDirectChildBin(rootItem, name);
    if (found) return found;
  }
  return null;
}

// Mirrors host.jsx's _collectFavoriteItemsRecursive: sub-bins become the favorite's "category"
// path (joined the same way, " > "); each leaf is classified as a "sequence" favorite (resolvable
// sequence guid) or a "media" favorite (resolvable media file path).
async function collectFavoriteItems(folderItem, categoryPath, treeSegments, out) {
  const children = await folderItem.getItems();
  for (const child of Array.isArray(children) ? children : []) {
    let childFolder = null;
    try { childFolder = premiere.FolderItem.cast(child); } catch (error) { childFolder = null; }
    if (childFolder) {
      const nextCategory = categoryPath ? `${categoryPath} > ${child.name}` : String(child.name || "");
      await collectFavoriteItems(childFolder, nextCategory, [...treeSegments, child.name || ""], out);
      continue;
    }

    let clipItem = null;
    try { clipItem = premiere.ClipProjectItem.cast(child); } catch (error) { clipItem = null; }
    if (!clipItem) continue;

    let isSeq = false;
    try { isSeq = await clipItem.isSequence(); } catch (error) { isSeq = false; }

    let sequenceID = "";
    let mediaPath = "";
    if (isSeq) {
      try {
        const sequence = await clipItem.getSequence();
        sequenceID = sequence ? guidToString(sequence.guid) : "";
      } catch (error) { sequenceID = ""; }
    } else {
      try { mediaPath = (await clipItem.getMediaFilePath()) || ""; } catch (error) { mediaPath = ""; }
    }

    out.push({
      name: child.name || "",
      category: categoryPath || "Favoritos",
      favoriteType: isSeq ? "sequence" : "media",
      sourceTreePath: [...treeSegments, child.name || ""].join("\\"),
      mediaPath,
      sequenceID,
      isSequence: isSeq,
      itemType: String(child.type || "")
    });
  }
}

// Registered as the catalog.favorites.read handler.
async function readFavoritesCatalog() {
  const templatePath = await getBundledTemplateProjectPath();
  const project = await premiere.Project.getActiveProject();
  if (!project) return { applicable: false, items: [], activeProjectPath: null, templatePath };

  if (normalizePath(project.path) !== normalizePath(templatePath)) {
    return { applicable: false, items: [], activeProjectPath: project.path, templatePath };
  }

  const rootItem = await project.getRootItem();
  const favoritesBin = await findFavoritesBin(rootItem);
  if (!favoritesBin) return { applicable: true, items: [], sourceProjectPath: project.path, templatePath };

  const items = [];
  await collectFavoriteItems(favoritesBin, "", [], items);
  return { applicable: true, items, sourceProjectPath: project.path, templatePath };
}

// --- Project items catalog (host.jsx's getProjectItemsListSafe/_collectProjectItemsRecursive,
// read-only reference) ---------------------------------------------------------------------
//
// Unlike favorites, this scans whatever project is currently open unconditionally - CEP itself has
// no template-project guard here either. The one thing worth excluding is the bundled template
// project's own contents (Adjustment Layer/Bars and Tone/... templates, favorites) if the user
// happens to have it open: none of that is meant to show up as an ordinary "project item" to insert,
// only through the generic-item/favorite mechanisms that already exist for it.
//
// treePath mirrors host.jsx's own convention exactly, since findProjectItemByTreePath (already
// built and host-tested for timeline.insertProjectItem) parses this exact shape: a leading "\",
// the project's own filename (with extension), then each bin name down to the item, all "\"-joined.
async function collectProjectItemCatalog(folderItem, categoryPath, treeSegments, out) {
  const children = await folderItem.getItems();
  for (const child of Array.isArray(children) ? children : []) {
    let childFolder = null;
    try { childFolder = premiere.FolderItem.cast(child); } catch (error) { childFolder = null; }
    if (childFolder) {
      const nextCategory = categoryPath ? `${categoryPath} > ${child.name}` : String(child.name || "");
      await collectProjectItemCatalog(childFolder, nextCategory, [...treeSegments, child.name || ""], out);
      continue;
    }

    let clipItem = null;
    try { clipItem = premiere.ClipProjectItem.cast(child); } catch (error) { clipItem = null; }
    let isSeq = false;
    let mediaPath = "";
    if (clipItem) {
      try { isSeq = await clipItem.isSequence(); } catch (error) { isSeq = false; }
      if (!isSeq) {
        try { mediaPath = (await clipItem.getMediaFilePath()) || ""; } catch (error) { mediaPath = ""; }
      }
    }

    let nodeId = "";
    try { nodeId = await child.getId(); } catch (error) { nodeId = ""; }

    out.push({
      name: child.name || "",
      category: categoryPath || "Projeto",
      nodeId,
      itemType: String(child.type || ""),
      isSequence: isSeq,
      treePath: "\\" + [...treeSegments, child.name || ""].join("\\"),
      mediaPath
    });
  }
}

// Registered as the catalog.projectItems.read handler.
async function readProjectItemCatalog() {
  const project = await premiere.Project.getActiveProject();
  if (!project) return { items: [] };

  const templatePath = await getBundledTemplateProjectPath();
  if (normalizePath(project.path) === normalizePath(templatePath)) {
    // The template project's own contents (generic-item templates, favorites) aren't ordinary
    // project items - matching host.jsx's isTemplateAsset exclusion, just done by skipping the
    // whole scan here instead of filtering per-item, since this entire project is template-only.
    return { items: [] };
  }

  const projectFileName = String(project.path || "").split(/[\\/]/).pop() || project.name || "Project";
  const rootItem = await project.getRootItem();
  const items = [];
  await collectProjectItemCatalog(rootItem, "", [projectFileName], items);
  return { items };
}

// Mirrors host.jsx's _importFavoriteProjectItem: search the whole project for an already-imported
// copy first (by media path for a media favorite, by name+isSequence for a sequence favorite,
// since a favorite sequence has no separately-tracked identity once imported), otherwise import
// fresh via the matching documented UXP call and organize the result into FX.palette_Assets.
// Unlike a generic item's template wrapper sequence, an imported favorite SEQUENCE is the actual
// favorited content, not throwaway packaging - it is kept, not deleted, after import.
async function resolveFavoriteProjectItem(project, favorite) {
  const rootItem = await project.getRootItem();
  const name = String(favorite.name || "");

  if (favorite.favoriteType === "sequence" || favorite.sequenceID) {
    const existing = await findFirstProjectItemRecursive(rootItem, async (item) => {
      if ((item.name || "") !== name) return false;
      let clipItem = null;
      try { clipItem = premiere.ClipProjectItem.cast(item); } catch (error) { return false; }
      try { return await clipItem.isSequence(); } catch (error) { return false; }
    });
    if (existing) return { projectItem: existing, imported: false };

    if (!favorite.sequenceID) throw new Error(`Favorite "${name}" has no sequenceID to import.`);
    const sourcePath = String(favorite.sourceProjectPath || "").trim() || await getBundledTemplateProjectPath();

    const beforeChildren = await rootItem.getItems();
    const beforeIds = new Set();
    for (const item of Array.isArray(beforeChildren) ? beforeChildren : []) {
      try { beforeIds.add(await item.getId()); } catch (error) { /* ignore */ }
    }

    const importSucceeded = await project.importSequences(sourcePath, [premiere.Guid.fromString(favorite.sequenceID)]);
    if (!importSucceeded) throw new Error(`Premiere rejected importing the favorite sequence "${name}".`);

    const afterChildren = await rootItem.getItems();
    const newRootItems = [];
    for (const item of Array.isArray(afterChildren) ? afterChildren : []) {
      let id = null;
      try { id = await item.getId(); } catch (error) { id = null; }
      if (id === null || !beforeIds.has(id)) newRootItems.push(item);
    }

    for (const candidate of newRootItems) {
      await ensureBinAndMoveProjectItem(project, candidate, "FX.palette_Assets");
    }

    const resolved = await findFirstProjectItemRecursive(rootItem, async (item) => {
      if ((item.name || "") !== name) return false;
      let clipItem = null;
      try { clipItem = premiere.ClipProjectItem.cast(item); } catch (error) { return false; }
      try { return await clipItem.isSequence(); } catch (error) { return false; }
    });
    if (!resolved) throw new Error(`Imported the favorite sequence but could not find "${name}" afterward.`);
    return { projectItem: resolved, imported: true };
  }

  const mediaPath = String(favorite.mediaPath || "").trim();
  if (!mediaPath) throw new Error(`Favorite "${name}" has no mediaPath to import.`);

  const existingMedia = await findFirstProjectItemRecursive(rootItem, async (item) => {
    let clipItem = null;
    try { clipItem = premiere.ClipProjectItem.cast(item); } catch (error) { return false; }
    let path = "";
    try { path = (await clipItem.getMediaFilePath()) || ""; } catch (error) { path = ""; }
    return !!path && normalizePath(path) === normalizePath(mediaPath);
  });
  if (existingMedia) return { projectItem: existingMedia, imported: false };

  // Unlike the sequence branch (importSequences always lands new items at project root,
  // regardless of any bin), importFiles takes the destination bin directly - no separate
  // find-then-move step needed here.
  const { targetBin } = await ensureBin(project, "FX.palette_Assets");
  const importSucceeded = await project.importFiles([mediaPath], true, targetBin, false);
  if (!importSucceeded) throw new Error(`Premiere rejected importing the favorite media "${name}".`);

  const resolvedMedia = await findFirstProjectItemRecursive(rootItem, async (item) => {
    let clipItem = null;
    try { clipItem = premiere.ClipProjectItem.cast(item); } catch (error) { return false; }
    let path = "";
    try { path = (await clipItem.getMediaFilePath()) || ""; } catch (error) { path = ""; }
    return !!path && normalizePath(path) === normalizePath(mediaPath);
  });
  if (!resolvedMedia) throw new Error(`Imported the favorite media but could not find "${name}" afterward.`);
  return { projectItem: resolvedMedia, imported: true };
}

// Mirrors _collectProjectItemsMatching/_findFirstProjectItemMatching (host.jsx): the matcher is
// applied to every node in the project tree, root included, not just leaves. seenIds/depth guard
// against a hang if the tree ever has a cycle (a bin nested inside itself) - a real search here was
// observed to hang indefinitely with no error, which a bare recursive walk gives no way to diagnose
// or recover from. matcher may be sync or async (always awaited) - a plain boolean-returning
// function works unchanged, since await on a non-promise value just resolves to that value.
async function findFirstProjectItemRecursive(folderItem, matcher, seenIds, depth) {
  seenIds = seenIds || new Set();
  depth = depth || 0;
  if (depth > 64) return null;
  let selfId = null;
  try { selfId = await folderItem.getId(); } catch (error) { selfId = null; }
  if (selfId !== null) {
    if (seenIds.has(selfId)) return null;
    seenIds.add(selfId);
  }
  if (await matcher(folderItem)) return folderItem;
  const children = await folderItem.getItems();
  for (const child of Array.isArray(children) ? children : []) {
    if (await matcher(child)) return child;
    let childFolder = null;
    try { childFolder = premiere.FolderItem.cast(child); } catch (error) { childFolder = null; }
    if (childFolder) {
      const found = await findFirstProjectItemRecursive(childFolder, matcher, seenIds, depth + 1);
      if (found) return found;
    }
  }
  return null;
}

function expectedGenericItemName(displayLabel, width, height) {
  return `${displayLabel}_${width}x${height}`;
}

// Mirrors _importAdjustmentLayerFromTemplate (host.jsx): reuse an already-organized item of the
// right size if one exists anywhere in the project; otherwise import the closest-resolution
// template sequence, move whatever landed at project root into FX.palette_Assets, locate the item
// by its expected name, then delete the now-empty imported wrapper sequence(s) - same order host.jsx
// itself uses, including its quirk of stopping at the first candidate that contains a match rather
// than moving every newly-added root item unconditionally.
let cachedGenericItemTemplatesJson = null;

async function ensureGenericProjectItem(project, genericKey, targetWidth, targetHeight) {
  // Fire-and-forget progress lines to the companion's own console (transport.js's sendDiagnosticLog)
  // - added to pin down exactly which step a hang was in for black_video/transparent_video (the
  // WebSocket response itself only ever gets sent once this whole function resolves/throws, so a
  // stuck step produces zero visible output otherwise; the plugin's own UXP DevTools console is
  // harder to reach than the companion's log, which was already being captured).
  const log = (step) => transport.sendDiagnosticLog(`[ensureGenericProjectItem:${genericKey}] ${step}`);

  log("start");
  const config = GENERIC_ITEM_TEMPLATES[genericKey];
  if (!config) throw new Error(`Generic item "${genericKey}" has no UXP template mapping yet.`);

  if (!cachedGenericItemTemplatesJson) {
    log("reading bundled template json");
    cachedGenericItemTemplatesJson = await readBundledTemplateJson("assets/template_project/generic_item_templates.json");
  }
  const json = cachedGenericItemTemplatesJson;
  const section = json[config.configKey];
  const templates = section && Array.isArray(section.templates) ? section.templates : [];
  if (templates.length === 0) throw new Error(`No template entries configured for "${genericKey}".`);

  let chosen = null;
  let bestScore = Infinity;
  for (const entry of templates) {
    if (!entry || !entry.sequenceID) continue;
    const width = Number(entry.width) || 0;
    const height = Number(entry.height) || 0;
    const score = Math.abs(width - targetWidth) + Math.abs(height - targetHeight);
    if (score < bestScore) { bestScore = score; chosen = entry; }
  }
  if (!chosen) throw new Error(`No usable template entry found for "${genericKey}".`);
  log(`chose template "${chosen.name}" (${chosen.sequenceID})`);

  const expectedName = expectedGenericItemName(config.displayLabel, chosen.width, chosen.height);
  const rootItem = await project.getRootItem();

  log("searching FX.palette_Assets for an already-existing item");
  const assetsBin = await findDirectChildBin(rootItem, "FX.palette_Assets");
  let existing = assetsBin
    ? await findFirstProjectItemRecursive(assetsBin, (item) => (item.name || "") === expectedName)
    : null;
  if (!existing) {
    log("searching project tree for an already-existing item");
    existing = await findFirstProjectItemRecursive(rootItem, (item) => (item.name || "") === expectedName);
  }
  if (existing) { log("found existing item, done"); return { projectItem: existing, imported: false, templateName: chosen.name }; }

  log("resolving bundled template project path");
  const templateProjectPath = await getBundledTemplateProjectPath();
  // Identified by id, not by name: a name-based diff here previously came back empty on every
  // attempt once a first hung/incomplete run had already left an unmoved orphan of the same name at
  // root - every later import legitimately added a new (differently-identified) item, but the name
  // match against that leftover orphan made it look like nothing new had appeared, so the item never
  // even got looked for, let alone moved - the exact same class of bug the sequence-cleanup diff
  // below was already fixed for.
  const beforeChildren = await rootItem.getItems();
  const beforeIdList = await Promise.all(
    (Array.isArray(beforeChildren) ? beforeChildren : []).map(async (item) => {
      try { return await item.getId(); } catch (error) { return null; }
    })
  );
  const beforeIds = new Set(beforeIdList.filter((id) => id !== null));
  const beforeSequences = await project.getSequences();
  const beforeSequenceGuids = new Set(beforeSequences.map((sequence) => guidToString(sequence.guid)));

  log(`calling Project.importSequences(${templateProjectPath}, [${chosen.sequenceID}])`);
  const importSucceeded = await project.importSequences(templateProjectPath, [premiere.Guid.fromString(chosen.sequenceID)]);
  log(`importSequences returned ${importSucceeded}`);
  if (!importSucceeded) throw new Error("Premiere rejected importing the generic-item template project.");

  const afterChildren = await rootItem.getItems();
  const afterList = Array.isArray(afterChildren) ? afterChildren : [];
  const afterIdList = await Promise.all(
    afterList.map(async (item) => {
      try { return await item.getId(); } catch (error) { return null; }
    })
  );
  const newRootItems = afterList.filter((_item, idx) => afterIdList[idx] === null || !beforeIds.has(afterIdList[idx]));
  log(`${newRootItems.length} new root item(s) after import`);

  let resolvedItem = null;
  for (const candidate of newRootItems) {
    let candidateFolder = null;
    try { candidateFolder = premiere.FolderItem.cast(candidate); } catch (error) { candidateFolder = null; }
    log(`moving candidate "${candidate.name}" into FX.palette_Assets`);
    await ensureBinAndMoveProjectItem(project, candidate, "FX.palette_Assets");
    const found = candidateFolder
      ? await findFirstProjectItemRecursive(candidateFolder, (item) => (item.name || "") === expectedName)
      : ((candidate.name || "") === expectedName ? candidate : null);
    if (found) { resolvedItem = found; break; }
  }
  if (!resolvedItem) {
    log("no match among moved candidates, searching whole project as fallback");
    resolvedItem = await findFirstProjectItemRecursive(rootItem, (item) => (item.name || "") === expectedName);
  }
  if (!resolvedItem) throw new Error(`Imported the template but could not find "${expectedName}" afterward.`);
  log("resolved item, cleaning up imported sequence(s)");

  // Identified by guid difference, not by name === chosen.name: a name-based filter previously
  // used here left this array empty (silently, since deleteSequence was then just never called)
  // whenever the imported sequence's actual name didn't exactly match, which is why the
  // AL_TEMPLATE_* wrapper sequence was observed still sitting in the project after a real import.
  const afterSequences = await project.getSequences();
  const importedSequences = afterSequences.filter((sequence) => !beforeSequenceGuids.has(guidToString(sequence.guid)));

  const sequenceCleanup = [];
  for (const sequence of importedSequences) {
    let deleted = false;
    let deleteError = null;
    try {
      deleted = await project.deleteSequence(sequence);
    } catch (error) {
      deleteError = error && error.message ? error.message : String(error);
    }
    sequenceCleanup.push({ name: sequence.name || null, deleted, deleteError });
  }

  log("done");
  return { projectItem: resolvedItem, imported: true, templateName: chosen.name, sequenceCleanup };
}

// Everything below ports host.jsx's _resolveInsertionTracks/_findAvailableVideoTrackAtTicks/
// _findAvailableAudioTrackAtTicks/_findAvailableVideoTrackInRange/_projectItemShouldSpanSelection/
// _selectionVideoSpan (read-only reference) to documented UXP calls. What CEP does beyond this -
// creating a brand new track via qe.project.addTracks() when every existing track is occupied -
// is QE-DOM-only with no known UXP equivalent, so this falls back to the originally resolved
// track instead, exactly like host.jsx's own fallback when track creation isn't attempted/fails.

async function trackHasClipAtTicks(track, ticks) {
  const items = await track.getTrackItems(premiere.Constants.TrackItemType.CLIP, false);
  for (const item of items) {
    const start = BigInt((await item.getStartTime()).ticks);
    const end = BigInt((await item.getEndTime()).ticks);
    if (start <= ticks && ticks < end) return true;
  }
  return false;
}

async function trackHasClipInRange(track, startTicks, endTicks) {
  const items = await track.getTrackItems(premiere.Constants.TrackItemType.CLIP, false);
  for (const item of items) {
    const start = BigInt((await item.getStartTime()).ticks);
    const end = BigInt((await item.getEndTime()).ticks);
    if (start < endTicks && startTicks < end) return true;
  }
  return false;
}

// Each returns { index, hadAvailableTrack }. When no existing track is free, CEP's own fallback
// (host.jsx) is to give up and reuse the original starting track - but UXP has no documented way
// to create a new track (checked exhaustively: Sequence, SequenceEditor, VideoTrack, AudioTrack,
// SequenceSettings, Application, and the full official changelog from the 25.2.0 beta through
// 26.3.0 - track renaming was added, track creation never was; CEP's own qe.project.addTracks is
// the legacy QE DOM this project has deliberately never used). Falling back to the *last* existing
// track instead of the original starting one is a deliberate improvement over host.jsx's own
// fallback: reusing the starting track risks silently overlapping the very clip the user just
// selected, which the last track is less likely to already contain. hadAvailableTrack lets the
// caller report when this fallback path was taken instead of hiding it.
async function findAvailableVideoTrackAtTicks(sequence, startIndex, ticks) {
  const count = await sequence.getVideoTrackCount();
  for (let index = startIndex; index < count; index += 1) {
    if (!(await trackHasClipAtTicks(await sequence.getVideoTrack(index), ticks))) return { index, hadAvailableTrack: true };
  }
  return { index: count > 0 ? count - 1 : startIndex, hadAvailableTrack: false };
}

async function findAvailableVideoTrackInRange(sequence, startIndex, startTicks, endTicks) {
  const count = await sequence.getVideoTrackCount();
  for (let index = startIndex; index < count; index += 1) {
    if (!(await trackHasClipInRange(await sequence.getVideoTrack(index), startTicks, endTicks))) return { index, hadAvailableTrack: true };
  }
  return { index: count > 0 ? count - 1 : startIndex, hadAvailableTrack: false };
}

async function findAvailableAudioTrackAtTicks(sequence, startIndex, ticks) {
  const count = await sequence.getAudioTrackCount();
  for (let index = startIndex; index < count; index += 1) {
    if (!(await trackHasClipAtTicks(await sequence.getAudioTrack(index), ticks))) return { index, hadAvailableTrack: true };
  }
  return { index: count > 0 ? count - 1 : startIndex, hadAvailableTrack: false };
}

async function findAvailableAudioTrackInRange(sequence, startIndex, startTicks, endTicks) {
  const count = await sequence.getAudioTrackCount();
  for (let index = startIndex; index < count; index += 1) {
    if (!(await trackHasClipInRange(await sequence.getAudioTrack(index), startTicks, endTicks))) return { index, hadAvailableTrack: true };
  }
  return { index: count > 0 ? count - 1 : startIndex, hadAvailableTrack: false };
}

const TICKS_PER_SECOND = 254016000000n;
const DEFAULT_GENERIC_DURATION_TICKS = 5n * TICKS_PER_SECOND;

function tickTimeToBigInt(tickTime) {
  if (!tickTime) return null;
  if (tickTime.ticks !== undefined && tickTime.ticks !== null) {
    try { return BigInt(tickTime.ticks); } catch (error) { /* fall through */ }
  }
  if (typeof tickTime.seconds === "number" && Number.isFinite(tickTime.seconds)) {
    return BigInt(Math.round(tickTime.seconds * Number(TICKS_PER_SECOND)));
  }
  return null;
}

async function getSequenceDurationTicks(project, projectItem) {
  if (!project || !projectItem || typeof project.getSequences !== "function") return null;
  try {
    const sequences = await project.getSequences();
    const itemName = String(projectItem.name || "");
    const itemId = typeof projectItem.getId === "function" ? String(await projectItem.getId()) : "";
    let matchedSeq = null;
    for (const seq of Array.isArray(sequences) ? sequences : []) {
      if (!seq) continue;
      if (itemId && typeof seq.getProjectItem === "function") {
        try {
          const seqProjItem = await seq.getProjectItem();
          if (seqProjItem && typeof seqProjItem.getId === "function" && String(await seqProjItem.getId()) === itemId) {
            matchedSeq = seq;
            break;
          }
        } catch (error) { /* ignore */ }
      }
      if (!matchedSeq && itemName && String(seq.name || "") === itemName) {
        matchedSeq = seq;
      }
    }
    if (!matchedSeq) return null;
    if (typeof matchedSeq.getEndTime === "function") {
      const endTicks = tickTimeToBigInt(await matchedSeq.getEndTime());
      if (endTicks !== null && endTicks > 0n) return endTicks;
    }
    // Fallback: max end time across the sequence's video and audio tracks.
    let maxEnd = 0n;
    const vCount = await matchedSeq.getVideoTrackCount();
    for (let i = 0; i < vCount; i += 1) {
      const items = await (await matchedSeq.getVideoTrack(i)).getTrackItems(premiere.Constants.TrackItemType.CLIP, false);
      for (const item of items) {
        const end = tickTimeToBigInt(await item.getEndTime());
        if (end !== null && end > maxEnd) maxEnd = end;
      }
    }
    const aCount = await matchedSeq.getAudioTrackCount();
    for (let i = 0; i < aCount; i += 1) {
      const items = await (await matchedSeq.getAudioTrack(i)).getTrackItems(premiere.Constants.TrackItemType.CLIP, false);
      for (const item of items) {
        const end = tickTimeToBigInt(await item.getEndTime());
        if (end !== null && end > maxEnd) maxEnd = end;
      }
    }
    return maxEnd > 0n ? maxEnd : null;
  } catch (error) {
    return null;
  }
}

async function getProjectItemDurationTicks(project, projectItem, mediaType) {
  if (!projectItem) return null;
  let clipItem = null;
  try { clipItem = premiere.ClipProjectItem.cast(projectItem); } catch (error) { clipItem = null; }
  const target = clipItem || projectItem;

  const mediaTypes = [];
  if (mediaType !== undefined && mediaType !== null) mediaTypes.push(mediaType);
  const anyType = premiere.Constants && premiere.Constants.MediaType ? premiere.Constants.MediaType.ANY : null;
  if (anyType !== null && !mediaTypes.includes(anyType)) mediaTypes.push(anyType);

  // 1. Marked In/Out points if both getters exist and return a valid positive span.
  let inPointTicks = 0n;
  if (typeof target.getInPoint === "function") {
    for (const mt of mediaTypes) {
      try {
        const inTicks = tickTimeToBigInt(await target.getInPoint(mt));
        if (inTicks !== null && inTicks >= 0n) { inPointTicks = inTicks; break; }
      } catch (error) { /* try next */ }
    }
  }
  if (typeof target.getInPoint === "function" && typeof target.getOutPoint === "function") {
    for (const mt of mediaTypes) {
      try {
        const inTicks = tickTimeToBigInt(await target.getInPoint(mt));
        const outTicks = tickTimeToBigInt(await target.getOutPoint(mt));
        if (inTicks !== null && outTicks !== null && outTicks > inTicks) {
          return outTicks - inTicks;
        }
      } catch (error) { /* try next */ }
    }
  }

  // 2. Source media duration via ClipProjectItem.getMedia().getDuration().
  if (typeof target.getMedia === "function") {
    try {
      const media = await target.getMedia();
      if (media && typeof media.getDuration === "function") {
        const rawDuration = await media.getDuration();
        const durTicks = tickTimeToBigInt(rawDuration);
        if (durTicks !== null && durTicks > 0n) {
          return durTicks > inPointTicks ? durTicks - inPointTicks : durTicks;
        }
      }
    } catch (error) { /* try next */ }
  }

  // 3. Direct getDuration() if exposed on this item type.
  if (typeof target.getDuration === "function") {
    try {
      const durTicks = tickTimeToBigInt(await target.getDuration());
      if (durTicks !== null && durTicks > 0n) {
        return durTicks > inPointTicks ? durTicks - inPointTicks : durTicks;
      }
    } catch (error) { /* try next */ }
  }

  // 4. Nested Sequence project item.
  let isSeq = false;
  if (typeof target.isSequence === "function") {
    try { isSeq = Boolean(await target.isSequence()); } catch (error) { isSeq = false; }
  }
  if (isSeq) {
    const seqDur = await getSequenceDurationTicks(project, projectItem);
    if (seqDur !== null && seqDur > 0n) {
      return seqDur > inPointTicks ? seqDur - inPointTicks : seqDur;
    }
  }

  return null;
}

async function resolveAvailableTracksForInsertion(
  project,
  sequence,
  startVideoIndex,
  startAudioIndex,
  insertionTicks,
  span,
  projectItem,
  fallbackVideoDurationTicks,
  fallbackAudioDurationTicks
) {
  const mediaTypeEnum = premiere.Constants && premiere.Constants.MediaType ? premiere.Constants.MediaType : null;
  const videoDurationTicks = await getProjectItemDurationTicks(project, projectItem, mediaTypeEnum ? mediaTypeEnum.VIDEO : null);
  const audioDurationTicks = await getProjectItemDurationTicks(project, projectItem, mediaTypeEnum ? mediaTypeEnum.AUDIO : null);
  const effectiveVideoDuration = videoDurationTicks !== null ? videoDurationTicks : (fallbackVideoDurationTicks || null);
  const effectiveAudioDuration = audioDurationTicks !== null ? audioDurationTicks : (fallbackAudioDurationTicks || null);

  // Even when a span trim will shrink the clip afterward (e.g. a 1s selected clip with a 5s
  // Adjustment Layer), createOverwriteItemAction first places the item at its full source
  // duration before createSetEndAction trims it — so the track must be clear for whichever
  // extends further: the target span OR the source item's full duration.
  let requiredVideoEndTicks = span ? span.endTicks : null;
  if (effectiveVideoDuration !== null && effectiveVideoDuration > 0n) {
    const sourceVideoEnd = insertionTicks + effectiveVideoDuration;
    if (requiredVideoEndTicks === null || sourceVideoEnd > requiredVideoEndTicks) {
      requiredVideoEndTicks = sourceVideoEnd;
    }
  }
  const requiredAudioEndTicks = effectiveAudioDuration !== null && effectiveAudioDuration > 0n
    ? insertionTicks + effectiveAudioDuration
    : null;

  const videoTrackResult = requiredVideoEndTicks !== null && requiredVideoEndTicks > insertionTicks
    ? await findAvailableVideoTrackInRange(sequence, startVideoIndex, insertionTicks, requiredVideoEndTicks)
    : await findAvailableVideoTrackAtTicks(sequence, startVideoIndex, insertionTicks);
  const audioTrackResult = requiredAudioEndTicks !== null && requiredAudioEndTicks > insertionTicks
    ? await findAvailableAudioTrackInRange(sequence, startAudioIndex, insertionTicks, requiredAudioEndTicks)
    : await findAvailableAudioTrackAtTicks(sequence, startAudioIndex, insertionTicks);

  return { videoTrackResult, audioTrackResult };
}

// Mirrors _resolveInsertionTracks: the track of the first selected item of each kind, or 0 if
// nothing of that kind is selected.
async function resolveInsertionTracks(sequence) {
  const videoTrackCount = await sequence.getVideoTrackCount();
  const audioTrackCount = await sequence.getAudioTrackCount();
  const audioMediaTypes = new Set();
  for (let index = 0; index < audioTrackCount; index += 1) {
    audioMediaTypes.add(guidToString(await (await sequence.getAudioTrack(index)).getMediaType()));
  }
  const selection = await sequence.getSelection();
  const items = selection ? await selection.getTrackItems() : [];
  let videoTrackIndex = 0;
  let audioTrackIndex = 0;
  for (const item of Array.isArray(items) ? items : []) {
    if (!audioMediaTypes.has(guidToString(await item.getMediaType()))) continue;
    const trackIndex = await item.getTrackIndex();
    if (trackIndex >= 0 && trackIndex < audioTrackCount) { audioTrackIndex = trackIndex; break; }
  }
  for (const item of Array.isArray(items) ? items : []) {
    if (audioMediaTypes.has(guidToString(await item.getMediaType()))) continue;
    const trackIndex = await item.getTrackIndex();
    if (trackIndex >= 0 && trackIndex < videoTrackCount) { videoTrackIndex = trackIndex; break; }
  }
  return { videoTrackIndex, audioTrackIndex };
}

// Mirrors _projectItemShouldSpanSelection's name regex exactly - CEP itself has no official
// per-item-type flag for this either, it matches display name the same way.
function projectItemShouldSpanSelection(name) {
  return /adjustment layer|bars and tone|black video|color matte|transparent video|universal counting leader/i
    .test(String(name || ""));
}

// Mirrors _selectionVideoSpan: the [min start, max end) across every selected *video* item.
async function selectionVideoSpan(sequence) {
  const videoTrackCount = await sequence.getVideoTrackCount();
  const videoMediaTypes = new Set();
  for (let index = 0; index < videoTrackCount; index += 1) {
    videoMediaTypes.add(guidToString(await (await sequence.getVideoTrack(index)).getMediaType()));
  }
  const selection = await sequence.getSelection();
  const items = selection ? await selection.getTrackItems() : [];
  let minStart = null;
  let maxEnd = null;
  let count = 0;
  for (const item of Array.isArray(items) ? items : []) {
    if (!videoMediaTypes.has(guidToString(await item.getMediaType()))) continue;
    const start = BigInt((await item.getStartTime()).ticks);
    const end = BigInt((await item.getEndTime()).ticks);
    if (end <= start) continue;
    if (minStart === null || start < minStart) minStart = start;
    if (maxEnd === null || end > maxEnd) maxEnd = end;
    count += 1;
  }
  if (minStart === null || maxEnd === null || count < 1) return null;
  return { startTicks: minStart, endTicks: maxEnd, count };
}

// Read-only pre-flight for the companion's own "no free track -> drive Add Tracks... first" flow
// (UXP has no API to create a Timeline track itself, so that has to happen via a native keystroke
// before insertion, not after - trying to undo an already-committed insertion instead was tried
// first and caused a real host hang, see TECHNICAL_PLAN.md). Deliberately checks at the current
// playhead rather than reproducing insertSelectedProjectItem's selection-span logic: this only ever
// decides whether to bother creating a track before the real insertion, which still runs its own
// exact (and unchanged) availability check regardless, so an imprecise pre-check here can only ever
// cost a redundant "add track" round trip, never a wrong final placement.
async function checkTrackAvailability(action) {
  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("Open a project before checking Timeline tracks.");
  const sequence = await project.getActiveSequence();
  if (!sequence) throw new Error("Open a sequence before checking Timeline tracks.");

  const genericKey = typeof action.payload.genericKey === "string" ? action.payload.genericKey.trim() : "";
  const treePath = typeof action.payload.treePath === "string" ? action.payload.treePath.trim() : "";
  const favoriteName = typeof action.payload.favoriteName === "string" ? action.payload.favoriteName.trim() : "";
  // Only a known generic item's fixed template tells us for sure which media kind(s) it needs -
  // a favorite or Project-panel item is arbitrary media, so both kinds are assumed needed for
  // those rather than guessing from e.g. a file extension.
  const mediaKinds = GENERIC_ITEM_MEDIA_KINDS[genericKey] || { video: true, audio: true };

  let projectItem = null;
  let shouldSpanSelection = false;
  let fallbackVideoDurationTicks = null;
  let fallbackAudioDurationTicks = null;
  if (genericKey && GENERIC_ITEM_TEMPLATES[genericKey]) {
    const config = GENERIC_ITEM_TEMPLATES[genericKey];
    shouldSpanSelection = projectItemShouldSpanSelection(config.displayLabel);
    fallbackVideoDurationTicks = DEFAULT_GENERIC_DURATION_TICKS;
    try {
      const frameSize = await sequence.getFrameSize();
      const width = Number(frameSize.width) || 0;
      const height = Number(frameSize.height) || 0;
      if (width > 0 && height > 0) {
        const expectedName = expectedGenericItemName(config.displayLabel, width, height);
        const rootItem = await project.getRootItem();
        projectItem = await findFirstProjectItemRecursive(rootItem, (item) => (item.name || "") === expectedName);
      }
    } catch (error) {
      projectItem = null;
    }
  } else if (treePath) {
    try {
      projectItem = await findProjectItemByTreePath(project, treePath);
      shouldSpanSelection = projectItem ? projectItemShouldSpanSelection(projectItem.name) : false;
    } catch (error) {
      projectItem = null;
    }
  } else if (favoriteName) {
    shouldSpanSelection = projectItemShouldSpanSelection(favoriteName);
    fallbackVideoDurationTicks = DEFAULT_GENERIC_DURATION_TICKS;
    fallbackAudioDurationTicks = DEFAULT_GENERIC_DURATION_TICKS;
    try {
      const rootItem = await project.getRootItem();
      projectItem = await findFirstProjectItemRecursive(rootItem, (item) => (item.name || "") === favoriteName);
    } catch (error) {
      projectItem = null;
    }
  }

  const resolvedTracks = await resolveInsertionTracks(sequence);
  const span = shouldSpanSelection ? await selectionVideoSpan(sequence) : null;
  const insertionTicks = span ? span.startTicks : BigInt((await sequence.getPlayerPosition()).ticks);
  const { videoTrackResult, audioTrackResult } = await resolveAvailableTracksForInsertion(
    project,
    sequence,
    resolvedTracks.videoTrackIndex,
    resolvedTracks.audioTrackIndex,
    insertionTicks,
    span,
    projectItem,
    fallbackVideoDurationTicks,
    fallbackAudioDurationTicks
  );

  return {
    needsVideo: mediaKinds.video,
    needsAudio: mediaKinds.audio,
    videoAvailable: videoTrackResult.hadAvailableTrack,
    audioAvailable: audioTrackResult.hadAvailableTrack,
    videoTrackIndex: resolvedTracks.videoTrackIndex,
    audioTrackIndex: resolvedTracks.audioTrackIndex
  };
}

async function collectNonFolderItemIds(folderItem, outIds, seenIds, depth) {
  outIds = outIds || [];
  seenIds = seenIds || new Set();
  depth = depth || 0;
  if (depth > 32) return outIds;
  let selfId = null;
  try { selfId = await folderItem.getId(); } catch (error) { selfId = null; }
  if (selfId !== null) {
    if (seenIds.has(selfId)) return outIds;
    seenIds.add(selfId);
  }
  const children = await folderItem.getItems();
  for (const child of Array.isArray(children) ? children : []) {
    let childFolder = null;
    try { childFolder = premiere.FolderItem.cast(child); } catch (error) { childFolder = null; }
    if (childFolder) {
      await collectNonFolderItemIds(childFolder, outIds, seenIds, depth + 1);
    } else if (typeof child.getId === "function") {
      try {
        const cid = await child.getId();
        if (cid !== null && cid !== undefined) outIds.push(String(cid));
      } catch (error) { /* ignore unreadable item */ }
    }
  }
  return outIds;
}

async function snapshotRootItems(action) {
  const genericKey = typeof action.payload.genericKey === "string" ? action.payload.genericKey.trim() : "";
  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("Open a project before creating a generic item.");
  const sequence = await project.getActiveSequence();
  if (!sequence) throw new Error("Open a sequence before creating a generic item.");
  const rootItem = await project.getRootItem();
  const config = GENERIC_ITEM_TEMPLATES[genericKey] || null;
  const frameSize = await sequence.getFrameSize();
  const width = Number(frameSize.width) || 0;
  const height = Number(frameSize.height) || 0;
  const expectedName = config && width > 0 && height > 0
    ? expectedGenericItemName(config.displayLabel, width, height)
    : (config ? config.displayLabel : "");

  let existingFound = false;
  if (config && config.reusable && expectedName) {
    const existing = await findFirstProjectItemRecursive(
      rootItem,
      (item) => (item.name || "") === expectedName
    );
    existingFound = Boolean(existing);
  }
  const itemIds = existingFound ? [] : await collectNonFolderItemIds(rootItem);
  return {
    existingFound,
    expectedName,
    reusable: Boolean(config && config.reusable),
    itemIds
  };
}

async function insertSelectedProjectItem(action) {
  const editMode = action.payload.editMode === "INSERT" ? "INSERT" : "OVERWRITE";
  const treePath = typeof action.payload.treePath === "string" ? action.payload.treePath.trim() : "";
  // Explicit track indices (the diagnostics panel's own numeric inputs) are honored as before;
  // omitting them (the companion's own payload) triggers the same selection-based auto-targeting
  // host.jsx always did, rather than defaulting to hardcoded track 0.
  const explicitVideoTrackIndex = action.payload.videoTrackIndex !== undefined
    ? readNonNegativeTrackIndex(action.payload.videoTrackIndex, "Video track index") : null;
  const explicitAudioTrackIndex = action.payload.audioTrackIndex !== undefined
    ? readNonNegativeTrackIndex(action.payload.audioTrackIndex, "Audio track index") : null;

  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("Open a project before inserting a Project item.");
  const sequence = await project.getActiveSequence();
  if (!sequence) throw new Error("Open a sequence before inserting a Project item.");

  const genericKey = typeof action.payload.genericKey === "string" ? action.payload.genericKey.trim() : "";
  const baselineItemIds = Array.isArray(action.payload.baselineItemIds) ? action.payload.baselineItemIds : null;
  const favorite = action.payload.favorite && typeof action.payload.favorite === "object" ? action.payload.favorite : null;

  let projectItem;
  let genericItemResolution = null;
  let favoriteResolution = null;
  if (favorite) {
    // Companion-driven "favorite item" request: find-or-import from the favorite's own source
    // project (usually the same bundled template project favorites are curated in) rather than
    // requiring the item to already be selected in the Project panel.
    if (!favorite.name) throw new Error("A favorite item name is required.");
    const resolved = await resolveFavoriteProjectItem(project, favorite);
    projectItem = resolved.projectItem;
    favoriteResolution = { favoriteType: favorite.favoriteType || null, imported: resolved.imported };
  } else if (genericKey && baselineItemIds !== null) {
    // Native File > New creation path: find the item Premiere just created (not in baselineItemIds),
    // optionally rename to <DisplayLabel>_<W>x<H>, file into FX.palette_Assets, and insert it.
    const rootItem = await project.getRootItem();
    const baselineSet = new Set(baselineItemIds.map((id) => String(id)));
    const newItem = await findFirstProjectItemRecursive(rootItem, async (item) => {
      if (!item || typeof item.getId !== "function") return false;
      let isFolder = false;
      try { isFolder = Boolean(premiere.FolderItem.cast(item)); } catch (e) { isFolder = false; }
      if (isFolder) return false;
      const cid = await item.getId();
      return cid !== null && cid !== undefined && !baselineSet.has(String(cid));
    });
    if (!newItem) {
      return { found: false, genericKey };
    }
    const config = GENERIC_ITEM_TEMPLATES[genericKey] || null;
    const expectedName = typeof action.payload.expectedName === "string" ? action.payload.expectedName.trim() : "";
    if (config && config.reusable && expectedName && (newItem.name || "") !== expectedName && typeof newItem.createSetNameAction === "function") {
      project.lockedAccess(() => {
        project.executeTransaction((compound) => {
          compound.addAction(newItem.createSetNameAction(expectedName));
        }, `FX.palette: Rename ${expectedName}`);
      });
    }
    await ensureBinAndMoveProjectItem(project, newItem, "FX.palette_Assets");
    projectItem = newItem;
    genericItemResolution = {
      genericKey,
      imported: false,
      createdNatively: true,
      expectedName: expectedName || newItem.name || null
    };
  } else if (genericKey) {
    // Companion-driven "generic item" request (Adjustment Layer, Bars and Tone, ...): find-or-import
    // from the bundled template project rather than resolving an already-existing selection/path.
    const frameSize = await sequence.getFrameSize();
    const resolved = await ensureGenericProjectItem(project, genericKey, Number(frameSize.width) || 0, Number(frameSize.height) || 0);
    projectItem = resolved.projectItem;
    genericItemResolution = {
      genericKey,
      imported: resolved.imported,
      templateName: resolved.templateName,
      sequenceCleanup: resolved.sequenceCleanup || null
    };
  } else if (treePath) {
    // Companion-driven: resolve by path instead of requiring the item to already be selected in
    // the Project panel - there is no official API to set that selection (ProjectItemSelection is
    // read-only), so a search-then-apply flow has no other way to target a specific item.
    projectItem = await findProjectItemByTreePath(project, treePath);
    if (!projectItem) throw new Error(`No Project item found at path "${treePath}".`);
  } else {
    // Diagnostics-panel probe: still supports "select in the Project panel, then click apply".
    const selection = await premiere.ProjectUtils.getSelection(project);
    const projectItems = selection ? await selection.getItems() : [];
    if (!Array.isArray(projectItems) || projectItems.length !== 1) {
      throw new Error("Select exactly one item in the Project panel before insertion.");
    }
    projectItem = projectItems[0];
  }
  if (!projectItem || typeof projectItem.getId !== "function") {
    throw new Error("The selected Project item is not insertable.");
  }
  const projectItemId = await projectItem.getId();

  const resolvedTracks = await resolveInsertionTracks(sequence);
  let videoTrackIndex = explicitVideoTrackIndex !== null ? explicitVideoTrackIndex : resolvedTracks.videoTrackIndex;
  let audioTrackIndex = explicitAudioTrackIndex !== null ? explicitAudioTrackIndex : resolvedTracks.audioTrackIndex;

  const shouldSpanSelection = projectItemShouldSpanSelection(projectItem.name);
  const span = shouldSpanSelection ? await selectionVideoSpan(sequence) : null;

  let insertionTicks = span ? span.startTicks : BigInt((await sequence.getPlayerPosition()).ticks);
  const insertionTime = premiere.TickTime.createWithTicks(insertionTicks.toString());

  const { videoTrackResult, audioTrackResult } = await resolveAvailableTracksForInsertion(
    project,
    sequence,
    videoTrackIndex,
    audioTrackIndex,
    insertionTicks,
    span,
    projectItem,
    genericKey ? DEFAULT_GENERIC_DURATION_TICKS : null,
    null
  );
  videoTrackIndex = videoTrackResult.index;
  audioTrackIndex = audioTrackResult.index;

  const instancesBefore = await findProjectItemInstancesAtTime(sequence, projectItemId, insertionTime);
  const editor = premiere.SequenceEditor.getEditor(sequence);
  let transactionSucceeded = false;

  project.lockedAccess(() => {
    const insertionAction = editMode === "OVERWRITE"
      ? editor.createOverwriteItemAction(projectItem, insertionTime, videoTrackIndex, audioTrackIndex)
      : editor.createInsertProjectItemAction(projectItem, insertionTime, videoTrackIndex, audioTrackIndex, false);
    transactionSucceeded = project.executeTransaction((compoundAction) => {
      compoundAction.addAction(insertionAction);
    }, `FX.palette: ${editMode === "OVERWRITE" ? "Overwrite" : "Insert"} ${projectItem.name || "Project item"}`);
  });

  if (!transactionSucceeded) throw new Error("Premiere rejected the Project item insertion transaction.");

  const instancesAfter = await findProjectItemInstancesAtTime(sequence, projectItemId, insertionTime);
  const insertedInstanceCount = Math.max(0, instancesAfter.length - instancesBefore.length);

  // Mirrors host.jsx: after insertion, stretch the newly inserted clip's end to match the
  // selection span exactly, rather than leaving it at the item's own default/still-image duration.
  let spanTrimSucceeded = null;
  if (span && insertedInstanceCount > 0) {
    const insertedOnVideoTrack = instancesAfter
      .slice(instancesBefore.length)
      .find((entry) => entry.mediaKind === "video" && entry.trackIndex === videoTrackIndex);
    if (insertedOnVideoTrack) {
      // Re-locate the inserted TrackItem object by start time + name, matching host.jsx's own
      // _findClipByStartOnTrack - findProjectItemInstancesAtTime already confirmed it exists but
      // only returns plain data, not the object createSetEndAction needs to be called on.
      const videoTrack = await sequence.getVideoTrack(videoTrackIndex);
      const trackItems = await videoTrack.getTrackItems(premiere.Constants.TrackItemType.CLIP, false);
      let targetItem = null;
      for (const item of trackItems) {
        const start = BigInt((await item.getStartTime()).ticks);
        if (start === span.startTicks && String(await item.getName()) === projectItem.name) { targetItem = item; break; }
      }
      if (targetItem && typeof targetItem.createSetEndAction === "function") {
        project.lockedAccess(() => {
          const setEndAction = targetItem.createSetEndAction(premiere.TickTime.createWithTicks(span.endTicks.toString()));
          spanTrimSucceeded = project.executeTransaction((compoundAction) => {
            compoundAction.addAction(setEndAction);
          }, `FX.palette: Stretch ${projectItem.name || "Project item"} to selection`);
        });
      } else {
        spanTrimSucceeded = false;
      }
    }
  }

  const insertedInstances = instancesAfter.slice(instancesBefore.length);
  // videoTrackResult/audioTrackResult are computed unconditionally for every insertion (Premiere's
  // own createInsertProjectItemAction takes both track indices regardless of what the item actually
  // contains), so an occupied video track would read as a "fallback" even for an audio-only item
  // that never touched a video track at all. Cross-checking against what actually landed
  // (insertedInstances' own mediaKind) is what keeps a fallback flag limited to a media kind this
  // specific insertion really needed a track for.
  const trackFallback = {
    video: !videoTrackResult.hadAvailableTrack && insertedInstances.some((entry) => entry.mediaKind === "video"),
    audio: !audioTrackResult.hadAvailableTrack && insertedInstances.some((entry) => entry.mediaKind === "audio")
  };

  return {
    projectItem: {
      id: projectItemId,
      name: projectItem.name || null,
      type: projectItem.type
    },
    genericItemResolution,
    favoriteResolution,
    editMode,
    insertionPoint: { ticks: insertionTicks.toString() },
    spanSelection: span ? { startTicks: span.startTicks.toString(), endTicks: span.endTicks.toString(), sourceItemCount: span.count } : null,
    spanTrimSucceeded,
    requestedTracks: { videoTrackIndex, audioTrackIndex },
    // true only when this insertion actually placed a clip of that media kind AND every existing
    // track of that kind at the target time/range was occupied, so UXP had no way to create a new
    // one and placed the item on the last existing track instead (see the comment above
    // findAvailableVideoTrackAtTicks) - a confirmed platform limit, not a bug.
    trackFallback,
    matchingInstanceCountBefore: instancesBefore.length,
    matchingInstanceCountAfter: instancesAfter.length,
    insertedInstanceCount,
    insertedInstances,
    verificationSucceeded: insertedInstanceCount > 0,
    transactionSucceeded,
    undoable: true
  };
}

// payload.include picks the parts to build: "project" (sequence names and guids), "projectSelection",
// "selection" (the timeline selection) and "catalogs". Absent, everything but the catalogs is built.
// Each part is read through the host, and the companion asks for this during a Nest (a codename, a
// snapshot, the audio-track check) where the catalogs - thousands of names - are never used.
async function readDiagnostics(action) {
  const requested = action && action.payload && Array.isArray(action.payload.include)
    ? new Set(action.payload.include)
    : null;
  const wants = (part) => (requested ? requested.has(part) : part !== "catalogs");

  const result = {
    capturedAt: new Date().toISOString(),
    host: {
      name: host.name || "Adobe Premiere",
      version: host.version || null,
      uxpVersion: versions.uxp || null
    },
    project: null,
    sequence: null,
    projectSelection: { count: 0, items: [] },
    timelineSelection: { count: 0, items: [] }
  };
  if (wants("catalogs")) result.catalogs = await readCatalogs();

  const project = await premiere.Project.getActiveProject();
  if (!project) return result;

  if (wants("project")) {
    const projectSequences = await project.getSequences();
    result.project = {
      name: project.name || null,
      guid: guidToString(project.guid),
      // Lets a caller compute a collision-free default name (e.g. the companion's FXN-NNN Nest
      // codename scheme) against real project state instead of guessing at a number.
      sequenceNames: (Array.isArray(projectSequences) ? projectSequences : []).map((entry) => entry.name || null),
      // GUIDs let the companion snapshot the project before a native (keystroke-driven) Nest and
      // hand the snapshot back to timeline.organizeNativeNest to find the sequence Premiere created.
      sequences: (Array.isArray(projectSequences) ? projectSequences : []).map((entry) => ({
        name: entry.name || null,
        guid: guidToString(entry.guid)
      }))
    };
  }

  if (wants("projectSelection")) {
    const projectSelection = await premiere.ProjectUtils.getSelection(project);
    if (projectSelection) {
      const projectItems = await projectSelection.getItems();
      result.projectSelection.items = await Promise.all(projectItems.map(describeProjectItem));
      result.projectSelection.count = result.projectSelection.items.length;
    }
  }

  const sequence = await project.getActiveSequence();
  if (!sequence) return result;

  result.sequence = {
    name: sequence.name || null,
    guid: guidToString(sequence.guid)
  };

  const selection = wants("selection") ? await sequence.getSelection() : null;
  if (selection) {
    const trackItems = await selection.getTrackItems();
    const selectedTrackItems = Array.isArray(trackItems) ? trackItems : [];
    result.timelineSelection.count = selectedTrackItems.length;
    const audioMediaTypes = new Set();
    const audioTrackCount = await sequence.getAudioTrackCount();
    for (let index = 0; index < audioTrackCount; index += 1) {
      const audioTrack = await sequence.getAudioTrack(index);
      audioMediaTypes.add(guidToString(await audioTrack.getMediaType()));
    }
    result.timelineSelection.items = await Promise.all(
      selectedTrackItems.map((item) => describeTrackItem(item, audioMediaTypes))
    );
  }

  return result;
}

// With reconstructEasing a preset's animated parameter is rebuilt as one keyframe per frame, each a few
// host calls (about a millisecond measured). A preset animated over minutes (a 12 minute shake) would
// need tens of thousands per parameter and outlast the companion's deadline for it, so a preset gets a
// budget of keyframes in total; the default keeps every ordinary preset at one per frame.
const DEFAULT_MAX_RECONSTRUCTED_KEYFRAMES = 12000;

// Which frames of an animation `segments` frames long get a keyframe. Within the budget: all of them.
// Past it: every `step`-th frame, plus the first, the last and the frame nearest each of the preset's
// own keyframes, so what the preset anchors is never skipped. Every chosen frame is one the dense
// version would also have had, so each sampled value is exactly on the dense curve.
function chooseSampleFrames(segments, budget, sourceKeys, originTicks, durationSeconds) {
  if (segments + 1 <= budget) {
    return { frames: Array.from({ length: segments + 1 }, (_, frame) => frame), step: 1 };
  }
  const step = Math.ceil(segments / Math.max(1, budget - 1));
  const wanted = new Set([0, segments]);
  for (let frame = step; frame < segments; frame += step) wanted.add(frame);
  sourceKeys.forEach((key) => {
    const offsetSeconds = (key.ticks - originTicks) / 254016000000;
    const frame = durationSeconds > 0 ? Math.round((offsetSeconds / durationSeconds) * segments) : 0;
    if (frame >= 0 && frame <= segments) wanted.add(frame);
  });
  return { frames: Array.from(wanted).sort((a, b) => a - b), step };
}

// A preset apply puts its effects on the clip in one transaction and writes their parameters in a
// second. When the second fails the effects would stay behind at their default values, a preset
// applied by half, so they are taken out again here. Only what this apply appended is touched: if
// the clip's effect chain is no longer exactly what it was plus those effects, or an effect is not
// the one that was appended, nothing is removed and the caller tells the user to Undo instead.
// createRemoveComponentAction is documented (Premiere 25.6+) but not yet host-tested.
async function removeInsertedPresetComponents(project, creations) {
  if (creations.length === 0) return { attempted: false, removed: false };
  try {
    const appendedPerChain = new Map();
    creations.forEach(({ state }) => appendedPerChain.set(state, (appendedPerChain.get(state) || 0) + 1));
    for (const [state, count] of appendedPerChain) {
      if (await state.chain.getComponentCount() !== state.componentCountBefore + count) {
        return { attempted: true, removed: false };
      }
    }
    const removals = [];
    for (const { state, entry } of creations) {
      const component = await state.chain.getComponentAtIndex(entry.componentIndex);
      if (!entry.filter.isAudio && await component.getMatchName() !== entry.filter.matchName) {
        return { attempted: true, removed: false };
      }
      removals.push({ chain: state.chain, component });
    }
    let removed = false;
    project.lockedAccess(() => {
      removed = project.executeTransaction((compound) => {
        removals.forEach(({ chain, component }) => compound.addAction(chain.createRemoveComponentAction(component)));
      }, "FX.palette: Remove the effects of a preset that could not be applied");
    });
    return { attempted: true, removed: removed === true };
  } catch (error) {
    return { attempted: true, removed: false };
  }
}

async function applyImportedEffectPreset(action) {
  if (!importedEffectPresetCatalog) throw new Error("Import a .prfpset catalog first.");
  const { preset } = resolveUniqueImportedEffectPreset(action.payload.name, action.payload.category);
  if (preset.filters.length < 1) throw new Error("The imported preset contains no filters.");
  const reconstructEasing = action.payload.reconstructEasing === true;

  const dedupedFilters = dedupeAudioFilterVariants(preset.filters);
  const hasAudioFilters = dedupedFilters.some((filter) => filter.isAudio);
  const hasVideoFilters = dedupedFilters.some((filter) => !filter.isAudio);
  if (hasAudioFilters && hasVideoFilters) {
    throw new Error("This preset mixes video and audio filters, which this executor does not yet reconstruct together. Apply the video and audio parts of this preset separately.");
  }

  const runtimeFilters = dedupedFilters.slice().reverse().map((filter) => ({
    ...filter,
    preparedParameters: filter.parameters.map((source) => {
      // Opaque parameters have no official ComponentParam representation this project can write
      // (the Distortion/Lumetri curve findings in PRESET_UXP_RESEARCH.md). They are left at the
      // effect's default and reported in skippedParameters instead of blocking the whole preset -
      // the user's call (2026-09-13): apply what can be applied and say what was left out.
      if (source.arbitrary) return { source, mode: "skipped" };
      if (!source.timeVarying || !source.keyframes) {
        return { source, mode: "static", hostValue: parsePrfpsetStaticHostValue(source) };
      }
      const sourceKeys = parsePrfpsetKeyframes(source);
      if (sourceKeys.length < 2) throw new Error(`Parameter ${source.index} of ${filter.matchName} is time-varying but has fewer than two keys.`);
      const valueType = sourceKeys[0].value.type;
      if (valueType !== "point" && valueType !== "number") {
        throw new Error(`Unsupported animated value type '${valueType}' at parameter ${source.index} of ${filter.matchName}.`);
      }
      if (sourceKeys.some((key) => key.value.type !== valueType)) {
        throw new Error(`Mixed keyframe value types at parameter ${source.index} of ${filter.matchName}.`);
      }
      return { source, mode: "animated", valueType, sourceKeys };
    })
  }));
  const skippedParameters = runtimeFilters.flatMap((filter) => filter.preparedParameters
    .filter((item) => item.mode === "skipped")
    .map((item) => ({
      effect: filter.displayName || filter.matchName, matchName: filter.matchName,
      index: item.source.index, name: item.source.name || null
    })));

  // The clip must be long enough for every animated parameter's last key relative to the shared
  // AnchorInPoint, not just its own internal span, since a parameter that starts late still needs
  // room to finish.
  const animatedEndOffsetsSeconds = runtimeFilters.flatMap((filter) =>
    filter.preparedParameters.filter((item) => item.mode === "animated")
      .map((item) => (item.sourceKeys[item.sourceKeys.length - 1].ticks - filter.anchorInPointTicks) / 254016000000));
  const longestSeconds = Math.max(0, ...animatedEndOffsetsSeconds);

  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("Open a project before applying the preset.");
  const sequence = await project.getActiveSequence();
  if (!sequence) throw new Error("Open a sequence before applying the preset.");
  const targets = hasAudioFilters ? await getSelectedAudioClips(sequence) : await getSelectedVideoClips(sequence);

  // A clip shorter than the preset's animation gets the part of the animation that fits: keyframes past
  // the end of the clip would never play, so the animation is cut at the clip's last frame (with the
  // value it has there) instead of the preset being refused. Reported as animationCutAtClipEnd.
  const clipDurationSeconds = new Map();
  for (const target of targets) clipDurationSeconds.set(target, (await target.getDuration()).seconds);
  let animationCut = false;

  const fps = (reconstructEasing && animatedEndOffsetsSeconds.length) ? await getSequenceFramesPerSecond(sequence) : null;
  const requestedBudget = Number(action.payload.maxKeyframes);
  const maxKeyframesTotal = Number.isFinite(requestedBudget) && requestedBudget > 0
    ? Math.floor(requestedBudget)
    : DEFAULT_MAX_RECONSTRUCTED_KEYFRAMES;
  const perParameterBudget = Math.max(2, Math.floor(maxKeyframesTotal / Math.max(1, animatedEndOffsetsSeconds.length * targets.length)));
  let samplingReduced = false;

  // Resolve per-clip state up front: its component chain, source In Point, and per-filter
  // placement (existing intrinsic component vs. one that still needs to be created).
  const targetStates = [];
  for (const target of targets) {
    const chain = await target.getComponentChain();
    const targetInPoint = await target.getInPoint();
    const resolvedFilters = [];
    for (const filter of runtimeFilters) {
      // Premiere's own <Intrinsic> flag (see parsePrfpsetCatalog) identifies fixed effects that
      // already exist on the chain, such as Motion and Opacity, without needing a maintained list
      // of known match names: appending a second one is both unavailable through
      // VideoFilterFactory and semantically wrong, so these must be targeted in place instead.
      if (filter.intrinsic) {
        const resolved = await findLastComponentByMatchName(chain, filter.matchName);
        if (!resolved) throw new Error(`Clip "${await target.getName()}" has no existing ${filter.matchName} component to target.`);
        resolvedFilters.push({ filter, intrinsic: true, componentIndex: resolved.index });
      } else {
        resolvedFilters.push({ filter, intrinsic: false, componentIndex: null });
      }
    }
    targetStates.push({ target, chain, targetInPoint, resolvedFilters, componentCountBefore: await chain.getComponentCount(), clipSeconds: clipDurationSeconds.get(target) });
  }

  // Insertion happens in one compound transaction across every clip, matching the single-Undo
  // convention already established by this project's other multi-clip probes.
  const creations = [];
  for (const state of targetStates) {
    // A video effect goes where Premiere puts one applied by hand (after the fixed components, and after
    // a text/shape clip's Graphic Group), keeping the preset's own order; audio effects go at the end.
    const videoBase = await firstEffectIndex(state.chain);
    let videoCreated = 0;
    for (const entry of state.resolvedFilters.filter((candidate) => !candidate.intrinsic)) {
      if (!entry.filter.isAudio) { entry.insertionIndex = videoBase + videoCreated; videoCreated += 1; }
      // AudioFilterFactory resolves by display name and takes the target item so it can create a
      // component already matching that clip's channel configuration, unlike VideoFilterFactory's
      // plain match-name creation. This mirrors the already host-tested timeline.applyAudioEffect
      // probe; writing parameters onto the result afterward has not itself been host-verified yet.
      const component = entry.filter.isAudio
        ? await premiere.AudioFilterFactory.createComponentByDisplayName(entry.filter.displayName, state.target)
        : await premiere.VideoFilterFactory.createComponent(entry.filter.matchName);
      creations.push({ state, entry, component });
    }
  }
  let insertionTransactionSucceeded = true;
  if (creations.length) {
    insertionTransactionSucceeded = false;
    project.lockedAccess(() => {
      insertionTransactionSucceeded = project.executeTransaction((compound) => {
        creations.forEach(({ state, entry, component }) => {
          compound.addAction(entry.filter.isAudio
            ? state.chain.createAppendComponentAction(component)
            : state.chain.createInsertComponentAction(component, entry.insertionIndex));
        });
      }, `FX.palette: Insert ${preset.name}`);
    });
    if (!insertionTransactionSucceeded) throw new Error("Premiere rejected the preset component insertion.");
  }
  const audioCreatedByState = new Map();
  creations.forEach(({ state, entry }) => {
    if (!entry.filter.isAudio) { entry.componentIndex = entry.insertionIndex; return; }
    const videoCount = creations.filter((c) => c.state === state && !c.entry.filter.isAudio).length;
    const already = audioCreatedByState.get(state) || 0;
    entry.componentIndex = state.componentCountBefore + videoCount + already;
    audioCreatedByState.set(state, already + 1);
  });

  const prepared = [];
  let parameterTransactionSucceeded = false;
  try {
    for (const state of targetStates) {
      for (const entry of state.resolvedFilters) {
        const filter = entry.filter;
        const component = await state.chain.getComponentAtIndex(entry.componentIndex);
        for (const item of filter.preparedParameters) {
          if (item.mode === "skipped") continue;
          const parameter = await component.getParam(item.source.index);
          const filterLabel = filter.isAudio ? `${filter.displayName} (audio)` : filter.matchName;
          const context = `clip "${await state.target.getName()}", filter ${filterLabel}, parameter ${item.source.index} (${item.source.name || "unnamed"}, controlType ${item.source.controlType})`;
          try {
            if (item.mode === "static") {
              const keyframe = await parameter.createKeyframe(item.hostValue);
              prepared.push({ state, filter, item, parameter, mode: "static", keyframe });
              continue;
            }
            const TICKS_PER_SECOND = 254016000000;
            const originTicks = item.sourceKeys[0].ticks;
            const lastKeyTicks = item.sourceKeys[item.sourceKeys.length - 1].ticks;
            const durationSeconds = (lastKeyTicks - originTicks) / TICKS_PER_SECOND;
            const presetType = typeof filter.presetType === "number" ? filter.presetType : 1;

            let timeScale = 1.0;
            let startOffsetSeconds;
            if (presetType === 2) {
              // Anchor to Out Point: align AnchorOutPoint with the target clip's end.
              const anchorOutTicks = filter.anchorOutPointTicks > 0 ? filter.anchorOutPointTicks : lastKeyTicks;
              startOffsetSeconds = state.clipSeconds - ((anchorOutTicks - originTicks) / TICKS_PER_SECOND);
            } else if (presetType === 0) {
              // Scale: stretch/compress the source clip span proportionally to the target clip.
              const sourceSpanSeconds = (filter.anchorOutPointTicks - filter.anchorInPointTicks) / TICKS_PER_SECOND;
              timeScale = sourceSpanSeconds > 0 ? (state.clipSeconds / sourceSpanSeconds) : 1.0;
              startOffsetSeconds = ((originTicks - filter.anchorInPointTicks) / TICKS_PER_SECOND) * timeScale;
            } else {
              // Anchor to In Point (default): align AnchorInPoint with the target clip's start.
              startOffsetSeconds = (originTicks - filter.anchorInPointTicks) / TICKS_PER_SECOND;
            }

            const scaledDurationSeconds = durationSeconds * timeScale;
            const visibleTargetStart = Math.max(0, -startOffsetSeconds);
            const visibleTargetEnd = Math.min(scaledDurationSeconds, state.clipSeconds - startOffsetSeconds);
            const visibleSeconds = visibleTargetEnd - visibleTargetStart;
            const cutAtClipEdge = visibleTargetStart > 1e-6 || visibleTargetEnd < scaledDurationSeconds - 1e-6;
            if (cutAtClipEdge) animationCut = true;
            if (visibleSeconds <= 0) continue;   // this parameter's animation falls completely outside the clip

            const keys = [];
            let sampleStepFrames = null;
            if (reconstructEasing) {
              const segments = Math.max(1, Math.round(visibleSeconds * fps));
              const shiftedOriginTicks = originTicks + Math.round((visibleTargetStart / timeScale) * TICKS_PER_SECOND);
              const chosen = chooseSampleFrames(
                segments,
                perParameterBudget,
                item.sourceKeys,
                shiftedOriginTicks,
                visibleSeconds / timeScale
              );
              sampleStepFrames = chosen.step;
              if (chosen.step > 1) samplingReduced = true;
              for (const frame of chosen.frames) {
                const targetLocalOffset = cutAtClipEdge
                  ? Math.min(visibleTargetStart + (frame / fps), visibleTargetEnd)
                  : visibleTargetStart + (visibleSeconds * (frame / segments));
                const sourceLocalOffset = timeScale > 0 ? (targetLocalOffset / timeScale) : targetLocalOffset;
                const sampledValue = item.valueType === "point"
                  ? sampleImportedPointCurve(item.sourceKeys, sourceLocalOffset, fps).value
                  : sampleImportedScalarCurve(item.sourceKeys, sourceLocalOffset, fps).value;
                const keyframe = await parameter.createKeyframe(createHostValue({ type: item.valueType, value: sampledValue }));
                keyframe.position = state.targetInPoint.add(premiere.TickTime.createWithSeconds(startOffsetSeconds + targetLocalOffset));
                if (typeof keyframe.setTemporalInterpolationMode === "function") {
                  await keyframe.setTemporalInterpolationMode(premiere.Constants.InterpolationMode.LINEAR);
                }
                keys.push(keyframe);
              }
            } else {
              for (const sourceKey of item.sourceKeys) {
                const targetLocalOffset = ((sourceKey.ticks - originTicks) / TICKS_PER_SECOND) * timeScale;
                if (targetLocalOffset < visibleTargetStart - 1e-6 || targetLocalOffset > visibleTargetEnd + 1e-6) continue;
                const keyframe = await parameter.createKeyframe(createHostValue(sourceKey.value));
                keyframe.position = state.targetInPoint.add(premiere.TickTime.createWithSeconds(startOffsetSeconds + targetLocalOffset));
                keys.push(keyframe);
              }
            }
            prepared.push({
              state, filter, item, parameter, mode: "animated", keys, durationSeconds: scaledDurationSeconds, startOffsetSeconds, sampleStepFrames,
              sampleStrategy: reconstructEasing ? "frame-sampled-approximation" : "principal-keys-only"
            });
          } catch (error) {
            const message = error && error.message ? error.message : String(error);
            throw new Error(`${message} (${context}, mode ${item.mode}${item.mode === "static" ? `, parsed value ${JSON.stringify(item.hostValue instanceof premiere.Color ? { r: item.hostValue.red, g: item.hostValue.green, b: item.hostValue.blue, a: item.hostValue.alpha } : item.hostValue)}` : `, valueType ${item.valueType}`})`);
          }
        }
      }
    }

    project.lockedAccess(() => {
      parameterTransactionSucceeded = project.executeTransaction((compound) => {
        prepared.forEach((entry) => {
          if (entry.mode === "static") { compound.addAction(entry.parameter.createSetValueAction(entry.keyframe, false)); return; }
          compound.addAction(entry.parameter.createSetTimeVaryingAction(true));
          entry.keys.forEach((keyframe) => compound.addAction(entry.parameter.createAddKeyframeAction(keyframe)));
        });
      }, `FX.palette: Apply ${preset.name}`);
    });
    if (!parameterTransactionSucceeded) throw new Error("Premiere rejected the imported preset parameter transaction.");
  } catch (error) {
    // The effects are already on the clip at this point; leave it as it was.
    const reason = String(error && error.message ? error.message : error).replace(/\.\s*$/, "");
    const rollback = await removeInsertedPresetComponents(project, creations);
    if (!rollback.attempted) throw new Error(reason + ".");
    throw new Error(rollback.removed
      ? `${reason}. The preset's effects were inserted and have been removed again, so the clip is as it was (the removal is one more step in Undo history).`
      : `${reason}. The preset's effects were already inserted and could not be removed automatically; Undo once to remove them.`);
  }

  const includeVerification = action.payload.includeVerification === true;
  const perClip = [];
  for (const state of targetStates) {
    const verification = [];
    if (includeVerification) {
      for (const entry of state.resolvedFilters) {
        const component = await state.chain.getComponentAtIndex(entry.componentIndex);
        // Read every parameter back from the host rather than trusting what was requested, so a wrong
        // value (or a wrong choice among audio channel-configuration variants) shows up here instead
        // of requiring a screenshot from Effect Controls to catch.
        const parameters = [];
        for (let parameterIndex = 0; parameterIndex < await component.getParamCount(); parameterIndex += 1) {
          const parameter = await component.getParam(parameterIndex);
          parameters.push({
            index: parameterIndex,
            displayName: parameter.displayName || null,
            startValue: serializePresetProbeValue(await parameter.getStartValue())
          });
        }
        verification.push({
          index: entry.componentIndex,
          intrinsic: entry.intrinsic,
          requestedMatchName: entry.filter.matchName,
          resultingMatchName: await component.getMatchName(),
          displayName: await component.getDisplayName(),
          parameters
        });
      }
    }
    const clipPrepared = prepared.filter((entry) => entry.state === state);
    const clipAnimated = clipPrepared.filter((entry) => entry.mode === "animated");
    perClip.push({
      targetClipName: await state.target.getName(),
      componentCountBefore: state.componentCountBefore,
      componentCountAfter: await state.chain.getComponentCount(),
      staticParameterCount: clipPrepared.filter((entry) => entry.mode === "static").length,
      animatedParameterCount: clipAnimated.length,
      animatedParameters: clipAnimated.map((entry) => ({
        filterMatchName: entry.filter.matchName, index: entry.item.source.index, name: entry.item.source.name,
        valueType: entry.item.valueType, sourceKeyframeCount: entry.item.sourceKeys.length,
        appliedKeyframeCount: entry.keys.length, durationSeconds: entry.durationSeconds,
        startOffsetSeconds: entry.startOffsetSeconds, sampleStrategy: entry.sampleStrategy,
        sampleStepFrames: entry.sampleStepFrames
      })),
      verification
    });
  }

  return {
    preset: { name: preset.name, category: preset.category },
    reconstructEasing,
    samplingReduced,
    animationCutAtClipEnd: animationCut,
    hasAudioFilters,
    targetClipCount: targets.length,
    sourceFilterCount: preset.filters.length,
    audioVariantsDeduped: preset.filters.length - dedupedFilters.length,
    sourceFilterOrder: preset.filters.map((filter) => filter.matchName),
    appliedFilterOrder: runtimeFilters.map((filter) => filter.matchName),
    longestAnimationSeconds: longestSeconds,
    framesPerSecond: fps,
    insertionSkipped: creations.length === 0,
    insertionTransactionSucceeded, parameterTransactionSucceeded,
    perClip,
    skippedParameters,
    reproductionModel: reconstructEasing ? "prfpset-frame-sampled-approximation" : "prfpset-principal-keyframes-only",
    fidelityNote: reconstructEasing
      ? "Frame-sampled easing is an approximation; the official UXP API exposes no Point/scalar tangent or velocity surface to restore exact curves. Host-verified accurate for typical speed/influence values; a keyframe with 100% influence on both sides (an extreme, uncommon ease setting) is a known-inaccurate case - see derivePrfpsetTemporalCurve's comment."
        + (samplingReduced ? " This preset is animated over so long that frames were sampled sparser than one per frame (sampleStepFrames); the first, the last and the preset's own keyframes are kept, and every sample is on the full-density curve." : "")
      : "Effects, static values and principal keyframe values/times are preserved; no dense helper keys are generated to imitate unavailable easing.",
    undoModelExpected: creations.length
      ? ["Undo imported preset parameters", "Undo inserted preset effects"]
      : ["Undo imported preset parameters"]
  };
}

async function classifySelectedTrackItems(sequence) {
  const selection = await sequence.getSelection();
  const selectedItems = selection ? await selection.getTrackItems() : [];
  const videoMediaTypes = new Set();
  const videoTrackCount = await sequence.getVideoTrackCount();
  for (let i = 0; i < videoTrackCount; i += 1) {
    const track = await sequence.getVideoTrack(i);
    videoMediaTypes.add(guidToString(await track.getMediaType()));
  }
  const audioMediaTypes = new Set();
  const audioTrackCount = await sequence.getAudioTrackCount();
  for (let i = 0; i < audioTrackCount; i += 1) {
    const track = await sequence.getAudioTrack(i);
    audioMediaTypes.add(guidToString(await track.getMediaType()));
  }
  const classified = await Promise.all(
    (Array.isArray(selectedItems) ? selectedItems : []).map(async (item) => {
      const mediaType = guidToString(await item.getMediaType());
      return {
        item,
        isVideo: videoMediaTypes.has(mediaType),
        isAudio: audioMediaTypes.has(mediaType) && !videoMediaTypes.has(mediaType)
      };
    })
  );
  return classified;
}

async function removeEffectsFromSelection(action) {
  const scope = String(action.payload.scope || "all").trim().toLowerCase();
  if (!["all", "video", "audio"].includes(scope)) {
    throw new Error(`Unsupported removeEffects scope: ${scope}`);
  }
  const effectNameRaw = String(action.payload.effectName || "").trim();
  const effectNameQuery = effectNameRaw.toLowerCase();

  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("Open a project before removing effects.");
  const sequence = await project.getActiveSequence();
  if (!sequence) throw new Error("Open a sequence before removing effects.");

  const classified = await classifySelectedTrackItems(sequence);
  const targets = classified.filter((entry) => {
    if (scope === "video") return entry.isVideo;
    if (scope === "audio") return entry.isAudio;
    return entry.isVideo || entry.isAudio;
  });
  if (targets.length === 0) {
    throw new Error(
      scope === "audio"
        ? "Select at least one audio clip in the Timeline."
        : "Select at least one clip in the Timeline."
    );
  }

  const removals = [];
  const affectedClips = new Set();
  for (const entry of targets) {
    const chain = await entry.item.getComponentChain();
    const count = await chain.getComponentCount();
    const fixedSet = entry.isAudio ? FIXED_AUDIO_COMPONENT_MATCH_NAMES : FIXED_VIDEO_COMPONENT_MATCH_NAMES;
    for (let idx = 0; idx < count; idx += 1) {
      const component = await chain.getComponentAtIndex(idx);
      const matchName = String((await component.getMatchName()) || "");
      if (fixedSet.has(matchName)) continue;
      const displayName = typeof component.getDisplayName === "function"
        ? String((await component.getDisplayName()) || "")
        : "";
      if (effectNameQuery) {
        const matchDisp = displayName.toLowerCase().includes(effectNameQuery);
        const matchInternal = matchName.toLowerCase().includes(effectNameQuery);
        if (!matchDisp && !matchInternal) continue;
      }
      removals.push({ chain, component, name: displayName || matchName });
      affectedClips.add(entry.item);
    }
  }

  if (removals.length === 0) {
    throw new Error(
      effectNameRaw
        ? `No "${effectNameRaw}" effect found on selected clips.`
        : "No removable effects found on selected clips."
    );
  }

  let transactionSucceeded = false;
  project.lockedAccess(() => {
    transactionSucceeded = project.executeTransaction((compound) => {
      removals.forEach(({ chain, component }) => {
        compound.addAction(chain.createRemoveComponentAction(component));
      });
    }, "FX.palette: Remove effects");
  });
  if (!transactionSucceeded) {
    throw new Error("Premiere rejected the effect removal transaction.");
  }
  return {
    removedCount: removals.length,
    affectedClipCount: affectedClips.size,
    removedNames: removals.map((r) => r.name),
    scope,
    undoable: true
  };
}

async function findComponentByMatchName(chain, targetMatchName) {
  const count = await chain.getComponentCount();
  for (let idx = 0; idx < count; idx += 1) {
    const component = await chain.getComponentAtIndex(idx);
    if ((await component.getMatchName()) === targetMatchName) {
      return component;
    }
  }
  return null;
}

async function findComponentParam(component, candidateNames, fallbackIndex) {
  const paramCount = typeof component.getParamCount === "function" ? await component.getParamCount() : 0;
  const lowered = candidateNames.map((n) => n.toLowerCase());
  for (let idx = 0; idx < paramCount; idx += 1) {
    const param = await component.getParam(idx);
    const disp = String((param && param.displayName) || "").trim().toLowerCase();
    if (disp && lowered.includes(disp)) {
      return param;
    }
  }
  if (typeof fallbackIndex === "number" && fallbackIndex >= 0 && (paramCount === 0 || fallbackIndex < paramCount)) {
    return component.getParam(fallbackIndex);
  }
  return null;
}

async function setIntrinsicParamOnSelection(action) {
  const paramKind = String(action.payload.param || "").trim().toLowerCase();
  const allowed = new Set(["opacity", "scale", "rotation", "reset_motion", "reset_opacity"]);
  if (!allowed.has(paramKind)) {
    throw new Error(`Unsupported intrinsic parameter action: ${paramKind}`);
  }
  const numericValue = action.payload.value !== undefined && action.payload.value !== null
    ? Number(action.payload.value)
    : null;
  if (["opacity", "scale", "rotation"].includes(paramKind) && (numericValue === null || !Number.isFinite(numericValue))) {
    throw new Error(`A numeric value is required for ${paramKind}.`);
  }

  const project = await premiere.Project.getActiveProject();
  if (!project) throw new Error("Open a project before adjusting clip properties.");
  const sequence = await project.getActiveSequence();
  if (!sequence) throw new Error("Open a sequence before adjusting clip properties.");

  const classified = await classifySelectedTrackItems(sequence);
  const videoClips = classified.filter((entry) => entry.isVideo).map((entry) => entry.item);
  if (videoClips.length === 0) {
    throw new Error("Select at least one video clip in the Timeline.");
  }

  const writes = [];
  for (const clip of videoClips) {
    const chain = await clip.getComponentChain();
    if (paramKind === "opacity" || paramKind === "reset_opacity") {
      const comp = await findComponentByMatchName(chain, "AE.ADBE Opacity");
      if (!comp) continue;
      const p = await findComponentParam(comp, ["Opacity", "Opacidade"], 0);
      if (!p) continue;
      const val = paramKind === "reset_opacity" ? 100 : Math.max(0, Math.min(100, numericValue));
      const kf = await p.createKeyframe(val);
      writes.push({ param: p, keyframe: kf });
    } else {
      const comp = await findComponentByMatchName(chain, "AE.ADBE Motion");
      if (!comp) continue;
      if (paramKind === "scale") {
        const p = await findComponentParam(comp, ["Scale", "Escala"], 1);
        if (!p) continue;
        const val = Math.max(0, Math.min(10000, numericValue));
        const kf = await p.createKeyframe(val);
        writes.push({ param: p, keyframe: kf });
      } else if (paramKind === "rotation") {
        const p = await findComponentParam(comp, ["Rotation", "Rotação", "Rotacao"], 4);
        if (!p) continue;
        const kf = await p.createKeyframe(numericValue);
        writes.push({ param: p, keyframe: kf });
      } else if (paramKind === "reset_motion") {
        const scaleP = await findComponentParam(comp, ["Scale", "Escala"], 1);
        if (scaleP) writes.push({ param: scaleP, keyframe: await scaleP.createKeyframe(100) });
        const rotP = await findComponentParam(comp, ["Rotation", "Rotação", "Rotacao"], 4);
        if (rotP) writes.push({ param: rotP, keyframe: await rotP.createKeyframe(0) });
        if (premiere.PointF) {
          const posP = await findComponentParam(comp, ["Position", "Posição", "Posicao"], 0);
          if (posP) writes.push({ param: posP, keyframe: await posP.createKeyframe(new premiere.PointF(0.5, 0.5)) });
          const ancP = await findComponentParam(comp, ["Anchor Point", "Ponto de ancoragem"], 5);
          if (ancP) writes.push({ param: ancP, keyframe: await ancP.createKeyframe(new premiere.PointF(0.5, 0.5)) });
        }
      }
    }
  }

  if (writes.length === 0) {
    throw new Error("Could not find the target intrinsic property on the selected clips.");
  }

  let transactionSucceeded = false;
  project.lockedAccess(() => {
    transactionSucceeded = project.executeTransaction((compound) => {
      writes.forEach(({ param, keyframe }) => {
        compound.addAction(param.createSetValueAction(keyframe, false));
      });
    }, `FX.palette: Set ${paramKind}`);
  });
  if (!transactionSucceeded) {
    throw new Error("Premiere rejected the property update transaction.");
  }
  return {
    affectedClipCount: videoClips.length,
    updatedParameterCount: writes.length,
    param: paramKind,
    value: numericValue,
    undoable: true
  };
}

// The transport (stage 5, TECHNICAL_PLAN.md) dispatches through this exact map, so a command
// received over the network can never do anything the diagnostics panel's own buttons could not
// already do - it is the same allowlisted, schema-validated action set, just a different caller.
const ACTION_HANDLERS = {
  "diagnostics.read": readDiagnostics,
  "catalog.videoEffects.read": readVideoEffectCatalog,
  "catalog.videoTransitions.read": readVideoTransitionCatalog,
  "catalog.favorites.read": readFavoritesCatalog,
  "catalog.projectItems.read": readProjectItemCatalog,
  "timeline.applyVideoEffect": applyVideoEffectToSelection,
  "catalog.effectPresets.read": readEffectPresetCatalog,
  "catalog.effectPresets.readFromPath": readPrfpsetFileAtPath,
  "catalog.effectPresets.importPrfpset": importPrfpsetCatalog,
  "timeline.applyImportedEffectPreset": applyImportedEffectPreset,
  "timeline.applyAudioEffect": applyAudioEffectToSelection,
  "timeline.applyVideoTransition": applyVideoTransitionToSelection,
  "timeline.createNest": createNestFromSelection,
  "timeline.organizeNativeNest": organizeNativeNest,
  "timeline.insertProjectItem": insertSelectedProjectItem,
  "timeline.checkTrackAvailability": checkTrackAvailability,
  "timeline.removeEffects": removeEffectsFromSelection,
  "timeline.setIntrinsicParam": setIntrinsicParamOnSelection,
  "timeline.snapshotRootItems": snapshotRootItems
};

// UXP Manifest v5 requires at least one entrypoint even for headless plugins. Rather than
// exposing a legacy mutation command in Premiere's Plugins menu, this command cleanly restarts
// the companion WebSocket transport and reloads the persisted .prfpset catalog token.
async function runReconnectCompanionCommand() {
  transport.stop();
  transport.start(ACTION_HANDLERS, executionAdapter);
  await restoreImportedPresetCatalogFromToken();
  const result = { ok: true, transport: transport.getStatus() };
  console.log("FX.palette reconnect command result:", JSON.stringify(result));
  return result;
}

entrypoints.setup({
  plugin: {
    // Fires automatically when Premiere loads the plugin, independent of the diagnostics panel ever
    // being opened - the actual "no configuration, just works" requirement behind the transport.
    create() {
      transport.start(ACTION_HANDLERS, executionAdapter);
      restoreImportedPresetCatalogFromToken();
    },
    destroy() { transport.stop(); }
  },
  commands: {
    reconnectCompanion: runReconnectCompanionCommand
  }
  // No "panels" entry: the shipped plugin shows no UI inside Premiere at all - everything
  // user-facing is the companion's own hotkey-triggered search palette. The former diagnostics
  // panel (index.html body, styles.css, wirePanel and the run* wrappers) was removed once it was
  // confirmed unused; its git history holds it if a probe UI is ever needed again.
});
