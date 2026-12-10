// ui/chatList.js - list of conversations (people and groups) + "start a chat"
import { loadUsers } from '../api.js';
import { $, openChat, title, fmtTime } from './util.js';

export function initList({ store, onLogout }) {
  $('logoutBtn').onclick = onLogout;
  $('newGroupBtn').onclick = () => openChat('new-group');
  $('newChatForm').onsubmit = (e) => {
    e.preventDefault();
    const name = $('newChatInput').value.trim().toLowerCase(), me = store.state().me;
    if (!name || name === me) return;
    $('newChatInput').value = '';
    openChat('u:' + name);
  };
  // suggestions are optional: if the server has no /api/users the box still works by typing
  $('newChatInput').onfocus = async () => {
    const users = await loadUsers();
    $('userSuggestions').replaceChildren(...users.map((u) => Object.assign(document.createElement('option'), { value: u })));
  };
}

export function renderList(s, store) {
  $('meName').textContent = s.me;
  const ul = $('chatList');
  const keys = store.chatKeys();
  if (!keys.length) {
    const li = document.createElement('li');
    li.className = 'empty'; li.textContent = 'No chats yet. Type a username above, or create a group.';
    ul.replaceChildren(li);
    return;
  }
  ul.replaceChildren(...keys.map((key) => {
    const msgs = s.chats[key] || [], last = msgs[msgs.length - 1], n = s.unread[key] || 0;
    const li = document.createElement('li'), row = document.createElement('button');
    row.className = 'row'; row.onclick = () => openChat(key);
    const top = document.createElement('div'); top.className = 'top';
    const name = document.createElement('b'); name.dir = 'auto';
    name.textContent = (key.startsWith('g:') ? '\u{1F465} ' : '') + title(key, s.groups);
    const time = document.createElement('span'); time.className = 'time'; time.textContent = last ? fmtTime(last.ts) : '';
    top.append(name, time);
    const bottom = document.createElement('div'); bottom.className = 'bottom';
    const prev = document.createElement('span'); prev.className = 'preview'; prev.dir = 'auto';
    // textContent: never parsed as HTML
    prev.textContent = last ? (last.from === s.me ? 'You: ' : (last.group ? last.from + ': ' : '')) + last.text.split('\n')[0] : 'No messages yet';
    bottom.append(prev);
    if (n) { const b = document.createElement('span'); b.className = 'badge'; b.textContent = n; bottom.append(b); }
    row.append(top, bottom); li.append(row);
    return li;
  }));
}
