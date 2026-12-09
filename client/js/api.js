// api.js - glue: wires transport + codec + store. UI code only calls this file.
import { codecs, uid } from './codec.js';
import { Transport } from './transport.js';
import { createStore } from './store.js';
import { BUILD } from './build.js';

export const store = createStore();

const RESEND_MS = 3000;
const SESSION = 'chat:session';
let lastHead = null, lastSyncAt = 0, resets = 0;       // shown in the debug panel
const waiting = new Map();   // request id -> {resolve, reject, timer} for create_group
let tr = null, codec = codecs.v1, me = null, syncing = false, deferredSeq = 0, timer = null, firstSync = true;
let defaults = { proto: 'v1', wsUrl: undefined, apiBase: '' };

// proto: 'v1' | 'legacy'. wsUrl / apiBase: overrides when the page is not served by the server.
export function configure(o) { defaults = { ...defaults, ...o }; }

// ---------- session + auth (HTTP; the chat itself runs over the WebSocket) ----------
const saveSession = (s) => { try { localStorage.setItem(SESSION, JSON.stringify(s)); } catch {} };
export function resume() { try { return JSON.parse(localStorage.getItem(SESSION) || 'null'); } catch { return null; } }

async function post(path, body) {
  let r;
  try {
    r = await fetch(defaults.apiBase + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  } catch { return { ok: false, error: 'Cannot reach the server' }; }
  let d = {};
  try { d = await r.json(); } catch {}
  if (!r.ok) return { ok: false, error: typeof d.detail === 'string' ? d.detail : (d.error || 'Request failed (' + r.status + ')') };
  return { ok: true, ...d };
}

// mode: 'login' | 'register'. On success the chat connection is started.
export async function authenticate(mode, username, password) {
  const r = await post('/api/' + mode, { username, password });
  if (!r.ok) return r;
  const user = r.username || username;
  if (mode === 'register') store.forget(user);       // new account = clean slate, even if the name was used before
  saveSession({ user, token: r.token });
  start(user, { token: r.token });
  return { ok: true };
}

// development shortcut: no password, works with the server as it is today
export function quickJoin(user) { saveSession({ user, token: null }); start(user); }

export function logout() {
  stop();
  try { localStorage.removeItem(SESSION); } catch {}
  store.clear();
}

export async function loadUsers() {
  try {
    const r = await fetch(defaults.apiBase + '/api/users');
    if (!r.ok) return [];
    const d = await r.json();
    return (d.users || []).filter((u) => u !== me);
  } catch { return []; }
}

// ---------- chat connection ----------
export function start(user, { token } = {}) {
  if (tr) tr.stop();
  clearInterval(timer);
  me = user; codec = codecs[defaults.proto] || codecs.v1; firstSync = true;
  store.init(user);
  const base = defaults.wsUrl || `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/${encodeURIComponent(user)}`;
  const url = token ? `${base}${base.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}` : base;
  tr = new Transport({ url, codec, onStatus: store.setStatus, onOpen, onFrame });
  tr.start();
  timer = setInterval(flush, 1000);   // checks every second; each message is re-sent at most every RESEND_MS
}

// what the debug panel shows (tap the status badge)
export function debugInfo() {
  const s = store.state();
  return {
    build: BUILD, user: me, protocol: codec.name, status: s.status,
    lastSeq: store.lastSeq(), maxSeqInCache: store.maxSeq(), serverHead: lastHead,
    pendingUnsent: store.pendingList().length, chats: Object.keys(s.chats).length, groups: Object.keys(s.groups).length,
    reconnects: tr ? tr.reconnects : 0, lastCloseCode: tr ? tr.lastCloseCode : '-',
    lastSync: lastSyncAt ? new Date(lastSyncAt).toLocaleTimeString() : '-', historyResets: resets,
  };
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

// Create a group (the creator is added by the server). Resolves with the group once the server confirms.
export function createGroup(name, members) {
  return new Promise((resolve, reject) => {
    const requestId = uid();
    const frame = codec.encodeCreateGroup({ requestId, name, members });
    if (frame == null) return reject(new Error('Groups need the v1 protocol'));
    if (!tr || !tr.send(frame)) return reject(new Error('Not connected'));
    const timer = setTimeout(() => { waiting.delete(requestId); reject(new Error('The server did not answer')); }, 5000);
    waiting.set(requestId, { resolve, reject, timer });
  });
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

function incoming(m, quiet = false) {
  if (!m.group && !m.to) m.to = me;                       // legacy frames carry no recipient
  m.state = m.from === me ? 'sent' : 'received';
  return store.add(m, { quiet });
}

// The server's seq numbers went backwards: it was reset. Drop what we cached from it and reload from seq 0.
function resync(why) {
  resets++;
  store.resetServer();
  syncing = true; deferredSeq = 0; firstSync = true;      // first sync after a reset is history, not "new" messages
  tr.send(codec.encodeSync(0));
  store.setNotice(why);
}

function onFrame(raw) {
  const ev = codec.decode(raw);
  switch (ev.kind) {
    case 'message': {
      const isNew = incoming(ev.msg);
      // a NEW message numbered at or below what we already have can only come from a reset server
      if (isNew && !syncing && ev.msg.seq && ev.msg.seq <= store.lastSeq()) { resync('The server was reset: history reloaded'); break; }
      // while syncing, hold lastSeq back: a live seq 6 must not hide a missing seq 5
      if (syncing) deferredSeq = Math.max(deferredSeq, ev.msg.seq); else store.advanceSeq(ev.msg.seq);
      break;
    }
    case 'sync': {
      lastHead = ev.head; lastSyncAt = Date.now();
      // the server's newest seq is below a seq we already hold (also from acks of our own messages): it was reset
      if (ev.head !== null && ev.head < store.maxSeq()) { resync('The server was reset: history reloaded'); break; }
      store.setGroups(ev.groups || []);                   // groups first, so messages land in a known group
      const quiet = firstSync && store.lastSeq() === 0;   // only the FIRST sync of a fresh device is silent history
      firstSync = false;
      let max = deferredSeq;
      for (const m of ev.msgs) { incoming(m, quiet); max = Math.max(max, m.seq); }
      syncing = false; store.advanceSeq(max);
      break;
    }
    case 'ack': store.markSent(ev.id, ev.seq); break;
    case 'group': {
      store.setGroups([ev.group]);
      const w = ev.requestId && waiting.get(ev.requestId);
      if (w) { clearTimeout(w.timer); waiting.delete(ev.requestId); w.resolve(ev.group); }
      break;
    }
    case 'error': {
      if (ev.id) store.markFailed(ev.id);                 // a refused message must not be re-sent forever
      else if (waiting.size) {                            // a refused create_group
        const [id, w] = waiting.entries().next().value;
        clearTimeout(w.timer); waiting.delete(id); w.reject(new Error(ev.text));
      }
      store.setNotice(ev.text);
      break;
    }
    default: break;                                        // pong, unknown
  }
}
