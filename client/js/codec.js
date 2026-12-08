// codec.js - the ONLY file that knows the wire format.
// Two codecs: "v1" (JSON envelope, uses models.py field names) and "legacy"
// (what server/main.py speaks today: {to,text} out, {from,text} in).
// A binary codec (Student 4's second protocol) plugs in here the same way.

export function uid() {
  // crypto.randomUUID only exists on HTTPS/localhost; phones use http://<laptop-ip>
  if (globalThis.crypto && crypto.randomUUID) return crypto.randomUUID();
  return 'm' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
}

// wire -> internal message {id, seq, from, to, group, text, ts}
function fromWire(d) {
  return {
    id: d.message_id, seq: d.seq || 0, from: d.sender_id,
    to: d.recipient_id || null, group: d.group_id || null,
    text: (d.payload || {}).text ?? '', ts: d.timestamp || 0,
  };
}

const v1 = {
  name: 'v1',
  reliable: true,    // server sends acks + seq, so the client tracks pending/resend
  heartbeat: true,   // server answers ping with pong
  encodeSend: (m) => JSON.stringify({
    type: 'send', message_id: m.id, recipient_id: m.to || null,
    group_id: m.group || null, payload: { text: m.text }, timestamp: m.ts,
  }),
  encodeSync: (lastSeq) => JSON.stringify({ type: 'sync_request', last_seq: lastSeq }),
  encodePing: () => JSON.stringify({ type: 'ping' }),
  decode(raw) {
    let d;
    try { d = JSON.parse(raw); } catch { return { kind: 'unknown' }; }
    switch (d.type) {
      case 'message': return { kind: 'message', msg: fromWire(d) };
      case 'ack': return { kind: 'ack', id: d.message_id, seq: d.seq };
      case 'sync_response': return { kind: 'sync', msgs: (d.messages || []).map(fromWire) };
      case 'pong': return { kind: 'pong' };
      case 'error': return { kind: 'error', text: (d.payload && d.payload.text) || 'error' };
      default: return { kind: 'unknown' };
    }
  },
};

const legacy = {
  name: 'legacy',
  reliable: false,   // no acks: a send is "sent" immediately
  heartbeat: false,  // current server would crash on a ping frame
  encodeSend: (m) => (m.group ? null : JSON.stringify({ to: m.to, text: m.text })),
  encodeSync: () => null,
  encodePing: () => null,
  decode(raw) {
    let d;
    try { d = JSON.parse(raw); } catch { return { kind: 'unknown' }; }
    if (d.error) return { kind: 'error', text: d.error };
    if ('from' in d) {
      return { kind: 'message', msg: { id: 'L' + uid(), seq: 0, from: d.from, to: null, group: null, text: d.text ?? '', ts: Date.now() } };
    }
    return { kind: 'unknown' };
  },
};

export const codecs = { v1, legacy };
