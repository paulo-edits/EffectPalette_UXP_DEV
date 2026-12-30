"use strict";

// Localhost transport (TECHNICAL_PLAN.md stage 5). Connects this plugin to the Python companion so
// every Premiere operation the product needs arrives as one execution-adapter.js action. This file
// only ever calls out over WebSocket; it never listens, matching the only network capability
// official UXP documentation describes (fetch/XHR/WebSocket as a client). The Python companion is
// therefore the server, and this plugin is the client that reconnects to it.
//
// The port and token below are fixed at build time on purpose: UXP's manifest network permission
// requires an exact pre-declared domain, so there is no way to negotiate a port at runtime without
// user configuration - and a fixed, unconfigured port is exactly what "no setup" requires. The token
// is a shared constant baked into this plugin bundle, not a real secret: anything shipped to the
// user's machine can be read by anything else running on that same machine with any code-execution
// capability of its own. Its purpose is to keep this channel from accidentally cross-talking with an
// unrelated local service that happens to speak a similar JSON-over-WebSocket protocol, not to
// defend against a co-located attacker - localhost-only Windows process isolation is what actually
// keeps other machines out; nothing here is a substitute for that.
const TRANSPORT_PORT = 58756;
const TRANSPORT_TOKEN = "fxpalette-uxp-transport-v1-2eaf1cf6a94b4a5b8f0e3b7c9a5d6e21";
const TRANSPORT_URL = `ws://localhost:${TRANSPORT_PORT}`;
// HTTP long-poll fallback for runtimes (such as Wine/Neutron) that do not yet implement WinRT's
// Windows.Networking.Sockets.MessageWebSocket behind UXP's WebSocket class. Windows continues to
// use WebSocket directly and never hits this fallback unless WebSocket fails repeatedly.
const HTTP_TRANSPORT_PORT = 58757;
const HTTP_TRANSPORT_URL = `http://localhost:${HTTP_TRANSPORT_PORT}`;
const WS_FAILURES_BEFORE_HTTP_FALLBACK = 2;

const RECONNECT_DELAYS_MS = [500, 1000, 2000, 3000, 5000];
// The companion talks to one plugin at a time. When another instance takes its connection it says
// so ({ type: "superseded" }) before closing this one, and this one then waits this long before
// trying again, so two live plugins do not knock each other off every half second.
// Long enough that two live plugins swap rarely; short enough that the other one is back soon after
// a plugin loaded from the Developer Tool is unloaded.
const SUPERSEDED_RECONNECT_DELAY_MS = 30000;
const WEBSOCKET_OPEN = 1;

let socket = null;
let stopped = true;
let reconnectAttempt = 0;
let wsFailureCount = 0;
let reconnectTimer = null;
let handshakeAcknowledged = false;
let supersededByAnother = false;
let handlersRef = null;
let executionAdapterRef = null;
let transportMode = "websocket"; // websocket | http
let httpSessionId = null;
let httpActive = false;
let httpPollAbort = null;
let httpSequence = 0;

// Read-only view of the connection, surfaced through diagnostics; it never drives the connection.
const state = {
  status: "disconnected", // disconnected | connecting | connected | error
  mode: "websocket",
  lastError: null,
  connectedSince: null,
  lastMessageAt: null
};

function setStatus(status, extra) {
  state.status = status;
  if (extra && extra.lastError !== undefined) state.lastError = extra.lastError;
  if (extra && extra.connectedSince !== undefined) state.connectedSince = extra.connectedSince;
}

function errorMessage(error) {
  return error && error.message ? error.message : String(error);
}

function scheduleReconnect(preferHttp) {
  // stop() must be final: the close event of the socket it just closed still fires afterwards,
  // and without this guard that event would schedule a fresh connection from a destroyed plugin.
  if (stopped || reconnectTimer) return;
  let delay;
  if (supersededByAnother) {
    delay = SUPERSEDED_RECONNECT_DELAY_MS;
    supersededByAnother = false;
  } else {
    delay = RECONNECT_DELAYS_MS[Math.min(reconnectAttempt, RECONNECT_DELAYS_MS.length - 1)];
    reconnectAttempt += 1;
  }
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    if (preferHttp) {
      openHttpSession();
    } else {
      openSocket();
    }
  }, delay);
}

function nextHttpClientId() {
  httpSequence += 1;
  return `uxp-${Date.now()}-${httpSequence}-${Math.random().toString(16).slice(2, 8)}`;
}

async function postHttpJson(path, body, signal) {
  const options = {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  };
  if (signal) options.signal = signal;
  const response = await fetch(`${HTTP_TRANSPORT_URL}${path}`, options);
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} on ${path}`);
  }
  return response.json();
}

async function sendHttpMessage(clientId, payload) {
  if (!clientId || typeof fetch !== "function") return false;
  try {
    await postHttpJson("/message", { clientId, token: TRANSPORT_TOKEN, payload });
    return true;
  } catch (error) {
    return false;
  }
}

async function runHttpPollLoop(clientId) {
  while (!stopped && httpActive && clientId === httpSessionId) {
    let controller = null;
    try {
      controller = typeof AbortController === "function" ? new AbortController() : null;
      httpPollAbort = controller;
      const url = `${HTTP_TRANSPORT_URL}/poll?clientId=${encodeURIComponent(clientId)}&token=${encodeURIComponent(TRANSPORT_TOKEN)}`;
      const response = await fetch(url, controller ? { signal: controller.signal } : undefined);
      if (stopped || !httpActive || clientId !== httpSessionId) return;
      if (response.status === 410 || response.status === 403) {
        break;
      }
      if (!response.ok) {
        throw new Error(`HTTP poll ${response.status}`);
      }
      const data = await response.json();
      const messages = data && Array.isArray(data.messages) ? data.messages : [];
      for (const rawMessage of messages) {
        if (stopped || !httpActive || clientId !== httpSessionId) return;
        state.lastMessageAt = new Date().toISOString();
        const message = typeof rawMessage === "string" ? JSON.parse(rawMessage) : rawMessage;
        if (!message || typeof message !== "object") continue;
        if (message.type === "superseded") {
          supersededByAnother = true;
          httpActive = false;
          handshakeAcknowledged = false;
          setStatus("disconnected", { connectedSince: null });
          scheduleReconnect(false);
          return;
        }
        if (message.type === "hello-ack") {
          continue;
        }
        const result = await executionAdapterRef.execute(message, handlersRef);
        await sendHttpMessage(clientId, result);
      }
    } catch (error) {
      if (stopped || !httpActive || clientId !== httpSessionId) return;
      httpActive = false;
      handshakeAcknowledged = false;
      setStatus("error", { lastError: errorMessage(error), connectedSince: null });
      scheduleReconnect(true);
      return;
    } finally {
      if (httpPollAbort === controller) httpPollAbort = null;
    }
  }
  if (!stopped && clientId === httpSessionId) {
    httpActive = false;
    handshakeAcknowledged = false;
    setStatus("disconnected", { connectedSince: null });
    scheduleReconnect(false);
  }
}

async function openHttpSession() {
  if (stopped || httpActive || socket) return;
  if (typeof fetch !== "function") {
    scheduleReconnect(false);
    return;
  }
  transportMode = "http";
  state.mode = "http";
  setStatus("connecting");
  const clientId = nextHttpClientId();
  httpSessionId = clientId;
  try {
    const ack = await postHttpJson("/hello", {
      type: "hello",
      schemaVersion: 1,
      token: TRANSPORT_TOKEN,
      clientId
    });
    if (stopped || clientId !== httpSessionId) return;
    if (!ack || ack.ok !== true) {
      throw new Error("HTTP companion handshake rejected.");
    }
    httpActive = true;
    handshakeAcknowledged = true;
    reconnectAttempt = 0;
    wsFailureCount = 0;
    setStatus("connected", { connectedSince: new Date().toISOString(), lastError: null });
    runHttpPollLoop(clientId);
  } catch (error) {
    if (stopped || clientId !== httpSessionId) return;
    httpActive = false;
    handshakeAcknowledged = false;
    httpSessionId = null;
    setStatus("error", { lastError: errorMessage(error) });
    // Alternate back to WebSocket in case the companion started after this probe.
    scheduleReconnect(false);
  }
}

function sendOn(ws, payload) {
  if (!ws) return false;
  // readyState is only consulted when the runtime exposes it - not every WebSocket implementation
  // does, and a missing property must not silently disable the transport.
  if (typeof ws.readyState === "number" && ws.readyState !== WEBSOCKET_OPEN) return false;
  try {
    ws.send(JSON.stringify(payload));
    return true;
  } catch (error) {
    // The socket closed between the check and the send; its close listener drives reconnection.
    return false;
  }
}

async function handleIncoming(ws, raw) {
  state.lastMessageAt = new Date().toISOString();
  let message;
  try {
    message = JSON.parse(raw);
  } catch (error) {
    return; // Not our protocol; ignore rather than crash the connection over a stray frame.
  }

  if (!handshakeAcknowledged) {
    if (message && message.type === "hello-ack" && message.ok === true) {
      handshakeAcknowledged = true;
      reconnectAttempt = 0;
      wsFailureCount = 0;
      transportMode = "websocket";
      state.mode = "websocket";
      setStatus("connected", { connectedSince: new Date().toISOString(), lastError: null });
    } else {
      // The server did not accept our token; do not treat any further traffic as trusted.
      try { ws.close(); } catch (error) { /* already closing */ }
    }
    return;
  }

  if (message && message.type === "superseded") {
    supersededByAnother = true;   // a notice, not an action: nothing to run and nothing to answer
    return;
  }

  // Every message after the handshake is one already-shaped executionAdapter action; the response
  // is that same executionAdapter result shape, echoing requestId so the companion can correlate it.
  // The reply goes to the socket the request arrived on: if that connection dropped while the
  // handler ran, the result is discarded rather than sent down a newer connection that never asked.
  const result = await executionAdapterRef.execute(message, handlersRef);
  sendOn(ws, result);
}

function openSocket() {
  if (stopped || socket || httpActive) return;
  if (typeof WebSocket === "undefined") {
    if (typeof fetch === "function") {
      openHttpSession();
      return;
    }
    // Defensive: if this UXP runtime does not expose WebSocket, fail visibly in diagnostics rather
    // than silently never connecting.
    setStatus("error", { lastError: "WebSocket is not available in this UXP runtime." });
    return;
  }
  transportMode = "websocket";
  state.mode = "websocket";
  setStatus("connecting");
  handshakeAcknowledged = false;
  let ws;
  try {
    ws = new WebSocket(TRANSPORT_URL);
  } catch (error) {
    wsFailureCount += 1;
    setStatus("error", { lastError: errorMessage(error) });
    if (wsFailureCount >= WS_FAILURES_BEFORE_HTTP_FALLBACK && typeof fetch === "function") {
      openHttpSession();
      return;
    }
    scheduleReconnect(false);
    return;
  }
  socket = ws;

  // Every listener checks it still belongs to the current socket. A superseded socket's late
  // close/error/message events must not touch the connection that replaced it.
  ws.addEventListener("open", () => {
    if (ws !== socket) return;
    if (!sendOn(ws, { type: "hello", schemaVersion: 1, token: TRANSPORT_TOKEN })) {
      setStatus("error", { lastError: "Could not send the transport handshake." });
    }
  });

  ws.addEventListener("message", (event) => {
    if (ws !== socket) return;
    handleIncoming(ws, event.data);
  });

  ws.addEventListener("close", () => {
    if (ws !== socket) return;
    const wasConnected = handshakeAcknowledged;
    socket = null;
    handshakeAcknowledged = false;
    setStatus("disconnected", wasConnected ? { connectedSince: null } : undefined);
    if (!wasConnected) {
      wsFailureCount += 1;
      if (wsFailureCount >= WS_FAILURES_BEFORE_HTTP_FALLBACK && typeof fetch === "function") {
        openHttpSession();
        return;
      }
    }
    scheduleReconnect(false);
  });

  ws.addEventListener("error", () => {
    if (ws !== socket) return;
    // The close event still fires after error and is what actually drives reconnection; this only
    // records the failure for diagnostics.
    setStatus("error", { lastError: "WebSocket connection error." });
  });
}

// handlers must be the same { actionType: handlerFunction } map index.js uses for everything, so
// the transport never has a different notion of what an action does than the plugin itself.
function start(handlers, executionAdapter) {
  handlersRef = handlers;
  executionAdapterRef = executionAdapter;
  stopped = false;
  reconnectAttempt = 0;
  wsFailureCount = 0;
  supersededByAnother = false;
  openSocket();
}

function stop() {
  stopped = true;
  if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
  httpActive = false;
  httpSessionId = null;
  if (httpPollAbort) {
    try { httpPollAbort.abort(); } catch (error) { /* best effort */ }
    httpPollAbort = null;
  }
  const ws = socket;
  socket = null;
  handshakeAcknowledged = false;
  if (ws) {
    try { ws.close(); } catch (error) { /* best effort */ }
  }
  setStatus("disconnected", { connectedSince: null });
}

function getStatus() {
  return { ...state };
}

// Fire-and-forget progress line, sent mid-request while an executionAdapter action is still
// awaiting (handleIncoming only sends the final result once execute() resolves) - used to diagnose
// a hang inside a long multi-step action (ensureGenericProjectItem, index.js) without needing the
// UXP plugin's own DevTools console, which is harder to reach than the companion's own log output.
function sendDiagnosticLog(message) {
  if (!handshakeAcknowledged) return;
  const frame = { type: "diagnostic.log", message: String(message) };
  if (transportMode === "http" && httpActive && httpSessionId) {
    sendHttpMessage(httpSessionId, frame);
    return;
  }
  sendOn(socket, frame);
}

module.exports = {
  start,
  stop,
  getStatus,
  sendDiagnosticLog,
  TRANSPORT_PORT,
  TRANSPORT_URL,
  HTTP_TRANSPORT_PORT,
  HTTP_TRANSPORT_URL,
  SUPERSEDED_RECONNECT_DELAY_MS
};
