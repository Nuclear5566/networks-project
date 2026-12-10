// codec.js - the ONLY file that knows the wire format of the real server (docs/protocol_specification.md).
// Two interchangeable protocols, chosen with ?protocol=json|binary on the WebSocket URL:
//   json   : text frames, {"type":"chat","to":"bob","message_id":"..","text":".."}
//   binary : Student 4's 19-byte-header frames, encoded/decoded by protocols/js/binary_protocol.js
// Both decode to the same events, so nothing outside this file cares which protocol is in use.

export function uid() {
  // crypto.randomUUID only exists on HTTPS/localhost; phones use http://<laptop-ip>.
  // The server accepts message ids of 1-64 chars from [A-Za-z0-9_.:-].
  if (globalThis.crypto && crypto.randomUUID) return crypto.randomUUID();
  return 'm' + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
}

// server timestamps are epoch SECONDS (float) on the wire, ISO-8601 strings in /api/history
const toMs = (t) => {
  if (typeof t === 'number') return Math.round(t * 1000);
  if (typeof t === 'string') { const p = Date.parse(t); return Number.isNaN(p) ? 0 : p; }
  return 0;
};
export { toMs };

// the dict both decoders produce -> an event the rest of the client understands
function normalize(d) {
  switch (d && d.type) {
    case 'chat':
      return { kind: 'message', msg: { id: d.message_id, from: d.from, to: d.to || null, group: d.group || null, text: d.text ?? '', ts: toMs(d.timestamp) || Date.now() } };
    case 'receipt': return { kind: 'receipt', id: d.message_id };            // the server stored our message
    case 'pong': return { kind: 'pong', ts: d.ts };
    case 'error': return { kind: 'error', text: d.reason || 'error' };
    default: return { kind: 'unknown' };
  }
}

const chatFields = (m) => (m.group ? { group: m.group } : { to: m.to });

export const jsonCodec = {
  name: 'json',
  binary: false,
  heartbeat: true,
  encodeSend: (m) => JSON.stringify({ type: 'chat', ...chatFields(m), message_id: m.id, text: m.text }),
  encodeAck: (id) => JSON.stringify({ type: 'ack', message_id: id }),
  encodePing: () => JSON.stringify({ type: 'ping', ts: Date.now() }),
  decode(raw) {
    try { return normalize(JSON.parse(raw)); } catch { return { kind: 'unknown' }; }
  },
};

function makeBinaryCodec(mod) {
  return {
    name: 'binary',
    binary: true,
    heartbeat: true,
    encodeSend: (m) => mod.encodeBinary({ type: 'chat', ...chatFields(m), message_id: m.id, text: m.text }),
    encodeAck: (id) => mod.encodeBinary({ type: 'ack', message_id: id }),
    encodePing: () => mod.encodeBinary({ type: 'ping', ts: Date.now() }),
    decode(data) {
      try { return normalize(mod.decodeBinary(data)); } catch { return { kind: 'unknown' }; }
    },
  };
}

// The binary codec is Student 4's file, served by the server at /protocols/js/. It is only loaded when needed,
// so JSON keeps working even if that file is unreachable.
export async function loadCodec(name, binaryModule = '/protocols/js/binary_protocol.js') {
  if (name === 'binary') return makeBinaryCodec(await import(binaryModule));
  return jsonCodec;
}
