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
  let me = null, status = 'offline', lastSeq = 0, notice = '';
  let chats = {};
  const byId = new Map();          // message id -> message: THE dedup index
  const subs = new Set();

  const save = () => {
    if (!me) return;
    try { localStorage.setItem(KEY(me), JSON.stringify({ chats, lastSeq })); } catch {}
  };
  const emit = () => { save(); subs.forEach((f) => { try { f(); } catch (e) { console.error(e); } }); };

  function load() {
    chats = {}; lastSeq = 0;
    try {
      const d = JSON.parse(localStorage.getItem(KEY(me)) || 'null');
      if (d) { chats = d.chats || {}; lastSeq = d.lastSeq || 0; }
    } catch {}
    byId.clear();
    for (const k in chats) for (const m of chats[k]) byId.set(m.id, m);
  }

  const chatKey = (m) => (m.group ? 'g:' + m.group : 'u:' + (m.from === me ? m.to : m.from));

  return {
    init(user) { me = user; load(); emit(); },
    subscribe(fn) { subs.add(fn); return () => subs.delete(fn); },
    state: () => ({ me, status, notice, lastSeq, chats }),
    lastSeq: () => lastSeq,
    chatKey,
    messages: (key) => chats[key] || [],
    // most recently active chat first
    chatKeys: () => Object.keys(chats).sort((a, b) => {
      const la = chats[a][chats[a].length - 1], lb = chats[b][chats[b].length - 1];
      return (lb ? lb.ts : 0) - (la ? la.ts : 0);
    }),

    // returns true if the message is new, false if it was a duplicate
    add(m) {
      const old = byId.get(m.id);
      if (old) {                                   // duplicate: never shown twice
        if (old.state === 'pending' && m.seq) { old.state = 'sent'; old.seq = m.seq; chats[chatKey(old)].sort(cmp); emit(); }
        return false;
      }
      byId.set(m.id, m);
      const list = (chats[chatKey(m)] ||= []);
      list.push(m); list.sort(cmp);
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

    pendingList: () => [...byId.values()].filter((m) => m.state === 'pending'),

    // only called with seqs of messages RECEIVED from the server, never from acks:
    // our own ack can carry a higher seq than a message we have not received yet.
    advanceSeq(n) { if (n > lastSeq) { lastSeq = n; save(); } },

    setStatus(s) { status = s; emit(); },
    setNotice(t) { notice = t; emit(); },
  };
}
