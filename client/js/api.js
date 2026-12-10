// api.js - glue between the UI and the server: HTTP (accounts, groups, history) + the chat WebSocket.
//
// How reliability works with the real server (docs/protocol_specification.md):
//   sending   : chat frame -> server stores it -> `receipt`. No receipt = stays "pending" and is re-sent
//               (same message_id) every 3 s and after every reconnect. The server dedups by message_id.
//   receiving : server pushes the message -> we ALWAYS answer `ack` (even for a duplicate, otherwise the
//               server sends it again on every connect). Duplicates are dropped by message_id.
//   offline   : the server pushes everything we have not acked right after we connect; /api/history
//               (the database) fills in the rest and is the source of truth.
import { loadCodec, uid, toMs } from './codec.js';
import { Transport } from './transport.js';
import { createStore } from './store.js';
import { BUILD } from './build.js';

export const store = createStore();

const RESEND_MS = 3000;           // re-send an unconfirmed message at most this often
const GROUP_POLL_MS = 8000;       // groups have no live notification, so we ask
const MAX_TEXT = 4000;            // server limit (message_validator.py)
const SESSION = 'chat:session', PW = 'chat:pw', PROTO = 'chat:protocol';

let tr = null, codec = null, me = null, password = null, gen = 0;
let flushTimer = null, groupTimer = null;
let inflight = [];                // ids sent on this connection that have no receipt/error yet (replies come in order)
const syncTimers = new Map();     // chat key -> debounce timer
let backlogTimer = null, awaitingBacklog = false;
let clockOffset = 0, firstSync = true, lastSyncAt = 0, lastRtt = null, pollBusy = false;
let defaults = { proto: 'json', wsUrl: undefined, apiBase: '', binaryModule: '/protocols/js/binary_protocol.js' };

// proto: 'json' | 'binary'. wsUrl / apiBase / binaryModule: overrides when the page is not served by the server.
export function configure(o) { defaults = { ...defaults, ...o }; }
export function savedProtocol() { try { return localStorage.getItem(PROTO) || 'json'; } catch { return 'json'; } }
export function setProtocol(p) { defaults.proto = p; try { localStorage.setItem(PROTO, p); } catch {} }

// ---------------------------------------------------------------- HTTP helpers
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

async function http(method, path, body) {
  let r;
  try {
    r = await fetch(defaults.apiBase + path, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined });
  } catch { return { ok: false, status: 0, error: 'Cannot reach the server' }; }
  let d = null;
  try { d = await r.json(); } catch {}
  if (!r.ok) return { ok: false, status: r.status, error: cap(d && typeof d.detail === 'string' ? d.detail : 'Request failed (' + r.status + ')') };
  return { ok: true, status: r.status, data: d };
}

const normName = (u) => String(u || '').trim().toLowerCase();             // the server only knows lower-case ids
const fromHistory = (h, me) => ({                                          // a stored message from /api/history
  id: h.message_id, from: h.sender_id, to: h.recipient_id || null, group: h.group_id || null,
  text: h.content, ts: toMs(h.timestamp), state: h.sender_id === me ? 'sent' : 'received',
});
const normGroup = (g) => ({ id: g.group_id, name: g.name, members: g.members || [], createdBy: g.created_by || null });

// ---------------------------------------------------------------- session + auth
const saveSession = (s) => { try { localStorage.setItem(SESSION, JSON.stringify(s)); } catch {} };
export function savedUser() { try { return (JSON.parse(localStorage.getItem(SESSION) || 'null') || {}).user || ''; } catch { return ''; } }
// The password is the WebSocket token (server design), so it is kept only for this tab (sessionStorage):
// closing the tab means logging in again.
export function resume() {
  try {
    const s = JSON.parse(localStorage.getItem(SESSION) || 'null');
    if (!s || !s.user) return null;
    if (s.quick) return { user: s.user, password: null };
    const pw = sessionStorage.getItem(PW);
    return pw ? { user: s.user, password: pw } : null;
  } catch { return null; }
}

// mode: 'login' | 'register'. On success the chat connection is started.
export async function authenticate(mode, username, pw) {
  const user = normName(username);
  const r = await http('POST', '/api/' + mode, { username: user, password: pw });
  if (!r.ok) return r;
  if (mode === 'register') store.forget(user);       // new account = clean slate, even if the name was used before
  saveSession({ user, quick: false });
  try { sessionStorage.setItem(PW, pw); } catch {}
  start(user, { password: pw });
  return { ok: true };
}

// development shortcut for a server running with MSG_AUTH=open (no passwords)
export function quickJoin(username) { const user = normName(username); saveSession({ user, quick: true }); start(user); }

export function logout() {
  stop();
  try { localStorage.removeItem(SESSION); sessionStorage.removeItem(PW); } catch {}
  store.clear();
}

export async function loadUsers() {
  const r = await http('GET', '/api/users');
  return r.ok && Array.isArray(r.data) ? r.data.map((u) => u.user_id).filter((u) => u !== me) : [];
}

// ---------------------------------------------------------------- groups
// The server creates groups over HTTP and does not notify members, so they are fetched (see syncServer/poll).
export async function createGroup(name, members) {
  const r = await http('POST', '/api/groups', { name, creator: me, members });
  if (!r.ok) throw new Error(r.status === 404 ? 'Unknown user: ' + r.error.replace(/^Unknown user: /, '') : r.error);
  const g = normGroup(r.data);
  store.addGroup(g);
  return g;
}

async function fetchGroups() {
  const r = await http('GET', '/api/groups?user=' + encodeURIComponent(me));
  return r.ok && Array.isArray(r.data) ? r.data.map(normGroup) : null;
}

async function pullHistory(key, startedAt) {
  const q = key.startsWith('g:') ? 'group=' + encodeURIComponent(key.slice(2)) : 'other=' + encodeURIComponent(key.slice(2));
  const r = await http('GET', `/api/history?user=${encodeURIComponent(me)}&${q}`);
  if (r.ok && Array.isArray(r.data)) store.syncChat(key, r.data.map((h) => fromHistory(h, me)), startedAt);
}

// Ask the server for groups; new ones get their history loaded too.
async function refreshGroups() {
  if (pollBusy || !me) return;
  pollBusy = true;
  const g0 = gen, startedAt = Date.now();
  try {
    const list = await fetchGroups();
    if (!list || g0 !== gen) return;
    const known = new Set(Object.keys(store.state().groups));
    store.replaceGroups(list, startedAt);
    await Promise.all(list.filter((g) => !known.has(g.id)).map((g) => pullHistory('g:' + g.id, startedAt)));
  } finally { pollBusy = false; }
}

// ---------------------------------------------------------------- syncing with the server's database
// Runs after every (re)connect: groups, then the full history of each conversation. The first run of a page
// load looks at every user (a new device does not know who it talked to); later runs only the known chats.
async function syncServer() {
  const g0 = gen, startedAt = Date.now(), first = firstSync;
  firstSync = false;
  const [usersR, groups] = await Promise.all([http('GET', '/api/users'), fetchGroups()]);
  if (g0 !== gen) return;
  if (groups) store.replaceGroups(groups, startedAt);
  const peers = new Set(Object.keys(store.state().chats).filter((k) => k.startsWith('u:')).map((k) => k.slice(2)));
  if (first && usersR.ok && Array.isArray(usersR.data)) usersR.data.forEach((u) => peers.add(u.user_id));
  peers.delete(me);
  const keys = [...peers].map((p) => 'u:' + p).concat(Object.keys(store.state().groups).map((id) => 'g:' + id));
  for (let i = 0; i < keys.length && g0 === gen; i += 6) await Promise.all(keys.slice(i, i + 6).map((k) => pullHistory(k, startedAt)));
  lastSyncAt = Date.now();
}

// A receipt carries no timestamp, so our own message keeps an estimated time until the server's stamp is known.
// Shortly after the last receipt of a burst, re-read that chat's history so every device shows the same order.
function scheduleChatSync(key) {
  if (!key) return;
  clearTimeout(syncTimers.get(key));
  const g0 = gen;
  syncTimers.set(key, setTimeout(() => { syncTimers.delete(key); if (g0 === gen && tr && tr.isOpen()) pullHistory(key, Date.now()); }, 1500));
}

// How far is this device's clock from the server's? Own messages are timestamped locally until the server
// stamps them, so they are shifted by this offset to sort correctly against messages stamped by the server.
async function estimateClock() {
  try {
    const t0 = Date.now();
    const r = await fetch(defaults.apiBase + '/health');
    const t1 = Date.now(), d = await r.json();
    if (typeof d.time === 'number') clockOffset = Math.round(d.time * 1000 - (t0 + t1) / 2);
  } catch {}
}

// ---------------------------------------------------------------- chat connection
export async function start(user, { password: pw = null } = {}) {
  stop();
  const g0 = ++gen;
  me = user; password = pw; firstSync = true; inflight = [];
  store.init(user);                                  // the UI shows this user straight away
  try { codec = await loadCodec(defaults.proto, defaults.binaryModule); }
  catch { store.setNotice('Could not load the ' + defaults.proto + ' protocol, using JSON'); codec = await loadCodec('json'); }
  if (g0 !== gen) return;                            // another start()/logout() happened meanwhile
  const base = defaults.wsUrl || `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/${encodeURIComponent(user)}`;
  const url = `${base}${base.includes('?') ? '&' : '?'}protocol=${codec.name}` + (pw ? `&token=${encodeURIComponent(pw)}` : '');
  tr = new Transport({ url, codec, onStatus: store.setStatus, onOpen, onFrame });
  tr.start();
  flushTimer = setInterval(flush, 1000);             // checks every second; each message is re-sent at most every RESEND_MS
  groupTimer = setInterval(() => { if (tr && tr.isOpen() && !(typeof document !== 'undefined' && document.hidden)) refreshGroups(); }, GROUP_POLL_MS);
}

export function stop() {
  gen++;                                             // invalidates any request still in flight
  if (tr) tr.stop();
  clearInterval(flushTimer); clearInterval(groupTimer); clearTimeout(backlogTimer); awaitingBacklog = false;
  syncTimers.forEach(clearTimeout); syncTimers.clear();
  tr = null; inflight = [];
}

// Send exactly what the user typed (no trimming). Target is a user OR a group.
export function sendMessage({ to = null, group = null, text }) {
  if (!text || (!to && !group)) return null;
  if (text.length > MAX_TEXT) { store.setNotice(`Message too long (max ${MAX_TEXT} characters)`); return null; }
  const m = { id: uid(), from: me, to, group, text, ts: Date.now() + clockOffset, state: 'pending' };
  store.add(m);
  transmit(m);
  return m;
}

function transmit(m) {
  m.lastTry = Date.now();
  if (tr && tr.send(codec.encodeSend(m))) { inflight = inflight.filter((i) => i !== m.id); inflight.push(m.id); }
}

// re-send every unconfirmed message (at most once per RESEND_MS unless forced)
function flush(force = false) {
  if (!tr || !tr.isOpen()) return;
  const now = Date.now();
  for (const m of store.pendingList()) {
    if (force || now - (m.lastTry || 0) >= RESEND_MS) transmit(m);
  }
}

function onOpen() {
  inflight = [];                                     // replies to frames of a dead connection never come
  flush(true);                                       // re-send what the server never confirmed
  estimateClock();
  // The server pushes our un-acked backlog right after connecting and only then reads our frames, so the answer
  // to this ping arrives AFTER the whole backlog. Only then do we read the database: pushed messages are
  // counted as new (unread), the history call fills in the rest silently.
  awaitingBacklog = true;
  tr.send(codec.encodePing());
  clearTimeout(backlogTimer);
  backlogTimer = setTimeout(backlogDone, 3000);      // no pong (should not happen): sync anyway
}

function backlogDone() {
  if (!awaitingBacklog) return;
  awaitingBacklog = false; clearTimeout(backlogTimer);
  syncServer();
}

function onFrame(raw) {
  const ev = codec.decode(raw);
  switch (ev.kind) {
    case 'message': {
      const m = ev.msg;
      if (!m.group && !m.to) m.to = me;
      m.state = m.from === me ? 'sent' : 'received';
      store.add(m);
      if (tr) tr.send(codec.encodeAck(m.id));        // ALWAYS ack, also duplicates, or the server re-sends forever
      if (m.group && !store.group(m.group)) refreshGroups();   // a group we have not heard of yet
      break;
    }
    case 'receipt':
      inflight = inflight.filter((i) => i !== ev.id);
      store.markSent(ev.id);
      scheduleChatSync(store.keyFor(ev.id));
      break;
    case 'error': {
      // error frames carry no message_id, but replies come back in the order we sent: it refers to the oldest
      const id = inflight.shift();
      if (id) store.markFailed(id);
      store.setNotice(cap(ev.text));
      break;
    }
    case 'pong':
      if (typeof ev.ts === 'number') lastRtt = Date.now() - ev.ts;
      backlogDone();
      break;
    default: break;
  }
}

// what the debug panel shows (tap the status badge)
export function debugInfo() {
  const s = store.state();
  return {
    build: BUILD, user: me, protocol: codec ? codec.name : defaults.proto, status: s.status,
    pendingUnsent: store.pendingList().length, chats: Object.keys(s.chats).length, groups: Object.keys(s.groups).length,
    pingMs: lastRtt === null ? '-' : lastRtt, clockOffsetMs: clockOffset,
    reconnects: tr ? tr.reconnects : 0, lastCloseCode: tr ? tr.lastCloseCode : '-',
    lastSync: lastSyncAt ? new Date(lastSyncAt).toLocaleTimeString() : '-',
  };
}

// helpers for automated tests only
export const _test = { goOffline: () => tr && tr.stop(), goOnline: () => tr && tr.start(), inflight: () => inflight.slice(), closeCode: () => (tr ? tr.lastCloseCode : '-') };
