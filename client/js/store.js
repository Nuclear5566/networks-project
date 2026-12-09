// store.js - all client state. No network code here.
// chats: key -> [message]. Key is 'u:<other user>' or 'g:<group id>', which is
// what keeps one-to-one logs and group logs apart.
// message: {id, seq, from, to, group, text, ts, state: 'pending'|'sent'|'received'}

const KEY = (u) => 'chat:v1:' + u;

// server seq order; unsent (seq 0) messages go last, ordered by local time
function cmp(a, b) {
  if (a.seq && b.seq) return a.seq - b.seq;
  if (!a.seq && !b.seq) return a.ts - b.ts;
  return a.seq ? -1 : 1;
}

export function createStore() {
  let me = null, status = 'offline', lastSeq = 0, notice = '', openKey = null;
  let chats = {}, unread = {}, groups = {};
  const byId = new Map();          // message id -> message: THE dedup index
  const subs = new Set();

  const save = () => {
    if (!me) return;
    try { localStorage.setItem(KEY(me), JSON.stringify({ chats, lastSeq, unread, groups })); } catch {}
  };
  const emit = () => { save(); subs.forEach((f) => { try { f(); } catch (e) { console.error(e); } }); };

  function load() {
    chats = {}; unread = {}; groups = {}; lastSeq = 0;
    try {
      const d = JSON.parse(localStorage.getItem(KEY(me)) || 'null');
      if (d) { chats = d.chats || {}; unread = d.unread || {}; groups = d.groups || {}; lastSeq = d.lastSeq || 0; }
    } catch {}
    byId.clear();
    for (const k in chats) for (const m of chats[k]) byId.set(m.id, m);
  }

  const chatKey = (m) => (m.group ? 'g:' + m.group : 'u:' + (m.from === me ? m.to : m.from));

  return {
    init(user) { me = user; openKey = null; notice = ''; load(); emit(); },
    // a brand-new account must not inherit a previous account's cached chats
    forget(user) { try { localStorage.removeItem(KEY(user)); } catch {} },
    // the server lost its data (e.g. restarted without a database): its seq numbers start over,
    // so everything that came from the old server is dropped; unsent messages are kept and re-sent
    resetServer() {
      const keep = [...byId.values()].filter((m) => m.state === 'pending');
      chats = {}; unread = {}; groups = {}; lastSeq = 0; byId.clear();
      for (const m of keep) { m.seq = 0; byId.set(m.id, m); (chats[chatKey(m)] ||= []).push(m); }
      emit();
    },
    clear() { me = null; openKey = null; chats = {}; unread = {}; groups = {}; lastSeq = 0; notice = ''; status = 'offline'; byId.clear(); emit(); },
    subscribe(fn) { subs.add(fn); return () => subs.delete(fn); },
    state: () => ({ me, status, notice, lastSeq, chats, unread, groups }),
    lastSeq: () => lastSeq,
    // highest seq anywhere in the cache, including acks of our own messages
    maxSeq: () => { let x = lastSeq; for (const m of byId.values()) if (m.seq > x) x = m.seq; return x; },
    chatKey,
    messages: (key) => chats[key] || [],
    // most recently active first; a group with no messages yet is still listed
    chatKeys: () => {
      const keys = new Set([...Object.keys(chats), ...Object.keys(groups).map((id) => 'g:' + id)]);
      const stamp = (k) => { const l = chats[k]; return l && l.length ? l[l.length - 1].ts : (groups[k.slice(2)] || {}).ts || 0; };
      return [...keys].sort((a, b) => stamp(b) - stamp(a));
    },
    group: (id) => groups[id] || null,
    setGroups(list) {
      for (const g of list) groups[g.id] = { ...groups[g.id], ...g, ts: (groups[g.id] && groups[g.id].ts) || Date.now() };
      emit();
    },

    // which chat is on screen (its messages are not counted as unread)
    setOpen(key) {
      openKey = key;
      if (key && unread[key]) { delete unread[key]; emit(); }
    },

    // returns true if the message is new, false if it was a duplicate.
    // quiet: do not count as unread (used for first-time history on a new device)
    add(m, { quiet = false } = {}) {
      const old = byId.get(m.id);
      if (old) {                                   // duplicate: never shown twice
        if (old.state === 'pending' && m.seq) { old.state = 'sent'; old.seq = m.seq; chats[chatKey(old)].sort(cmp); emit(); }
        return false;
      }
      const key = chatKey(m);
      byId.set(m.id, m);
      const list = (chats[key] ||= []);
      list.push(m); list.sort(cmp);
      if (m.from !== me && !quiet && key !== openKey) unread[key] = (unread[key] || 0) + 1;
      emit();
      return true;
    },

    markSent(id, seq) {
      const m = byId.get(id);
      if (!m || m.state !== 'pending') return;
      m.state = 'sent'; m.seq = seq;
      chats[chatKey(m)].sort(cmp);
      emit();
    },

    markFailed(id) {                               // server refused it (e.g. not a group member): stop re-sending
      const m = byId.get(id);
      if (!m || m.state !== 'pending') return;
      m.state = 'failed'; emit();
    },

    pendingList: () => [...byId.values()].filter((m) => m.state === 'pending'),

    // only called with seqs of messages RECEIVED from the server, never from acks:
    // our own ack can carry a higher seq than a message we have not received yet.
    advanceSeq(n) { if (n > lastSeq) { lastSeq = n; save(); } },

    setStatus(s) { status = s; emit(); },
    setNotice(t) { notice = t; emit(); },
  };
}
