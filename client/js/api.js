// api.js - glue: wires transport + codec + store. UI code only calls this file.
import { codecs, uid } from './codec.js';
import { Transport } from './transport.js';
import { createStore } from './store.js';

export const store = createStore();

const RESEND_MS = 3000;
let tr = null, codec = codecs.v1, me = null, syncing = false, deferredSeq = 0, timer = null;

// proto: 'v1' | 'legacy'.  wsUrl: override (e.g. when the page is not served by the server)
export function start(user, { proto = 'v1', wsUrl } = {}) {
  if (tr) tr.stop();
  clearInterval(timer);
  me = user; codec = codecs[proto] || codecs.v1;
  store.init(user);
  const url = wsUrl || `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/${encodeURIComponent(user)}`;
  tr = new Transport({ url, codec, onStatus: store.setStatus, onOpen, onFrame });
  tr.start();
  timer = setInterval(flush, 1000);   // checks every second; each message is re-sent at most every RESEND_MS
}

export function stop() { if (tr) tr.stop(); clearInterval(timer); tr = null; }

// Send exactly what the user typed (no trimming). Target is a user OR a group.
export function sendMessage({ to = null, group = null, text }) {
  if (!text || (!to && !group)) return null;
  const m = { id: uid(), seq: 0, from: me, to, group, text, ts: Date.now(), state: codec.reliable ? 'pending' : 'sent' };
  store.add(m);
  const ok = tr && tr.send(codec.encodeSend(m));
  m.lastTry = ok ? Date.now() : 0;
  if (!codec.reliable && !ok) store.setNotice('Not connected: message not sent');
  return m;
}

function onOpen() {
  // catch up first, then re-send what the server never acked (server dedups by id)
  syncing = !!codec.encodeSync(0); deferredSeq = 0;
  tr.send(codec.encodeSync(store.lastSeq()));
  flush(true);
}

// re-send every unacked message (at most once per RESEND_MS unless forced)
function flush(force = false) {
  if (!tr || !tr.isOpen()) return;
  const now = Date.now();
  for (const m of store.pendingList()) {
    if (!force && now - (m.lastTry || 0) < RESEND_MS) continue;
    if (tr.send(codec.encodeSend(m))) m.lastTry = now;
  }
}

function incoming(m) {
  if (!m.group && !m.to) m.to = me;                       // legacy frames carry no recipient
  m.state = m.from === me ? 'sent' : 'received';
  store.add(m);
}

function onFrame(raw) {
  const ev = codec.decode(raw);
  switch (ev.kind) {
    case 'message':
      incoming(ev.msg);
      // while syncing, hold lastSeq back: a live seq 6 must not hide a missing seq 5
      if (syncing) deferredSeq = Math.max(deferredSeq, ev.msg.seq); else store.advanceSeq(ev.msg.seq);
      break;
    case 'sync': {
      let max = deferredSeq;
      for (const m of ev.msgs) { incoming(m); max = Math.max(max, m.seq); }
      syncing = false; store.advanceSeq(max);
      break;
    }
    case 'ack': store.markSent(ev.id, ev.seq); break;
    case 'error': store.setNotice(ev.text); break;
    default: break;                                        // pong, unknown
  }
}
