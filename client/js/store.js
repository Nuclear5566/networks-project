// store.js - all client state. No network code here.
// chats: key -> [message]. Key is 'u:<other user>' or 'g:<group id>', which is what keeps
// one-to-one logs and group logs apart.
// message: {id, from, to, group, text, ts, rx, state: 'pending'|'sent'|'received'|'failed'}
//   ts = time in ms on the SERVER's clock (messages are ordered by it); rx = when this browser got it.
// The server database is the source of truth: after talking to it, syncChat() makes the local copy match.

const KEY = (u) => 'chat:v2:' + u;

// order by server time; the id only breaks exact ties so every device sorts the same way
const cmp = (a, b) => a.ts - b.ts || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

export function createStore() {
  let me = null, status = 'offline', notice = '', openKey = null;
  let chats = {}, unread = {}, groups = {};
  const byId = new Map();          // message id -> message: THE dedup index
  const subs = new Set();

  const save = () => {
    if (!me) return;
    try { localStorage.setItem(KEY(me), JSON.stringify({ chats, unread, groups })); } catch {}
  };
  const emit = () => { save(); subs.forEach((f) => { try { f(); } catch (e) { console.error(e); } }); };

  function load() {
    chats = {}; unread = {}; groups = {};
    try {
      const d = JSON.parse(localStorage.getItem(KEY(me)) || 'null');
      if (d) { chats = d.chats || {}; unread = d.unread || {}; groups = d.groups || {}; }
    } catch {}
    byId.clear();
    for (const k in chats) for (const m of chats[k]) byId.set(m.id, m);
  }

  const chatKey = (m) => (m.group ? 'g:' + m.group : 'u:' + (m.from === me ? m.to : m.from));
  const drop = (key, ids) => {                    // remove messages from a chat (and the index)
    chats[key] = (chats[key] || []).filter((m) => !ids.has(m.id));
    for (const id of ids) byId.delete(id);
    if (!chats[key].length) delete chats[key];
  };

  return {
    init(user) { me = user; openKey = null; notice = ''; load(); emit(); },
    // a brand-new account must not inherit a previous account's cached chats
    forget(user) { try { localStorage.removeItem(KEY(user)); } catch {} },
    clear() { me = null; openKey = null; chats = {}; unread = {}; groups = {}; notice = ''; status = 'offline'; byId.clear(); emit(); },
    subscribe(fn) { subs.add(fn); return () => subs.delete(fn); },
    state: () => ({ me, status, notice, chats, unread, groups }),
    chatKey,
    messages: (key) => chats[key] || [],
    group: (id) => groups[id] || null,
    keyFor: (id) => (byId.has(id) ? chatKey(byId.get(id)) : null),
    // most recently active first; a group with no messages yet is still listed
    chatKeys: () => {
      const keys = new Set([...Object.keys(chats), ...Object.keys(groups).map((id) => 'g:' + id)]);
      const stamp = (k) => { const l = chats[k]; return l && l.length ? l[l.length - 1].ts : (groups[k.slice(2)] || {}).seen || 0; };
      return [...keys].sort((a, b) => stamp(b) - stamp(a));
    },

    // which chat is on screen (its messages are not counted as unread)
    setOpen(key) {
      openKey = key;
      if (key && unread[key]) { delete unread[key]; emit(); }
    },

    // returns true if the message is new, false if it was a duplicate.
    // quiet: do not count as unread (history loaded from the server, not a message that just arrived)
    add(m, { quiet = false } = {}) {
      const old = byId.get(m.id);
      if (old) {                                   // duplicate: never shown twice
        if (old.state === 'pending' && m.state === 'sent') { old.state = 'sent'; old.ts = m.ts || old.ts; chats[chatKey(old)].sort(cmp); emit(); }
        return false;
      }
      m.rx = Date.now();
      const key = chatKey(m);
      byId.set(m.id, m);
      const list = (chats[key] ||= []);
      list.push(m); list.sort(cmp);
      if (m.from !== me && !quiet && key !== openKey) unread[key] = (unread[key] || 0) + 1;
      emit();
      return true;
    },

    markSent(id) {                                 // the server answered with a receipt: it is stored
      const m = byId.get(id);
      if (!m || m.state !== 'pending') return;
      m.state = 'sent'; emit();
    },
    markFailed(id) {                               // the server refused it: stop re-sending
      const m = byId.get(id);
      if (!m || m.state !== 'pending') return;
      m.state = 'failed'; emit();
    },
    pendingList: () => [...byId.values()].filter((m) => m.state === 'pending'),

    // Make one chat match the server's full history (messages: normalized, oldest first).
    // Anything we cached that the server does not have is removed (e.g. the database was wiped),
    // except unsent messages, and messages that arrived after this sync started (startedAt).
    syncChat(key, serverMsgs, startedAt) {
      const ids = new Set(serverMsgs.map((m) => m.id));
      for (const sm of serverMsgs) {
        const old = byId.get(sm.id);
        if (old) {
          old.ts = sm.ts || old.ts;                // the server's timestamp wins
          if (old.state === 'pending') old.state = 'sent';
        } else {
          sm.rx = Date.now(); byId.set(sm.id, sm); (chats[key] ||= []).push(sm);
        }
      }
      const stale = new Set((chats[key] || []).filter((m) => m.state !== 'pending' && m.state !== 'failed' && !ids.has(m.id) && m.rx < startedAt).map((m) => m.id));
      if (stale.size) drop(key, stale);
      if (chats[key]) chats[key].sort(cmp);
      emit();
    },

    // groups: array of {id, name, members, createdBy} = everything the server says we belong to
    replaceGroups(list, startedAt) {
      const next = {};
      for (const g of list) next[g.id] = { ...g, seen: (groups[g.id] && groups[g.id].seen) || Date.now() };
      for (const id of Object.keys(groups)) {
        if (next[id]) continue;                    // a group the server no longer knows: forget it and its messages
        const old = (chats['g:' + id] || []).filter((m) => m.state !== 'pending' && m.rx < startedAt).map((m) => m.id);
        drop('g:' + id, new Set(old)); delete unread['g:' + id];
      }
      groups = next; emit();
    },
    addGroup(g) { groups[g.id] = { ...g, seen: (groups[g.id] && groups[g.id].seen) || Date.now() }; emit(); },

    setStatus(s) { status = s; emit(); },
    setNotice(t) { notice = t; emit(); },
  };
}
