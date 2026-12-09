// ui/chat.js - one conversation: message log + composer.
// SAFE RENDERING: message text is only ever set with textContent (never innerHTML),
// bubbles use white-space: pre-wrap (keeps \n, tabs, spaces) and dir="auto" (Arabic).
import { sendMessage } from '../api.js';
import { $, openChat, title, fmtClock, dayLabel, sameDay } from './util.js';

let curKey = null;

// 'u:bob' -> {to:'bob'}   'g:12' -> {group:'12'}
const target = (key) => (key.startsWith('g:') ? { group: key.slice(2) } : { to: key.slice(2) });

export function initChat() {
  const input = $('input');
  $('backBtn').onclick = () => openChat(null);
  const grow = () => { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, 120) + 'px'; };
  input.oninput = grow;
  input.onkeydown = (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); $('composer').requestSubmit(); } };
  $('composer').onsubmit = (e) => {
    e.preventDefault();
    const text = input.value;                          // sent exactly as typed, no trimming
    if (!text.trim() || !curKey) return;
    sendMessage({ ...target(curKey), text });
    input.value = ''; grow(); input.focus();           // keep the keyboard open
  };
}

export function renderChat(s, key, store) {
  const opened = key !== curKey;
  curKey = key;
  $('chatTitle').textContent = title(key, s.groups);
  const g = key.startsWith('g:') ? s.groups[key.slice(2)] : null;
  $('chatSub').textContent = g ? g.members.join(', ') : '';       // who is in the group
  $('chatSub').hidden = !g;
  const ul = $('messages');
  const nearBottom = ul.scrollHeight - ul.scrollTop - ul.clientHeight < 80;
  let prev = null;
  ul.replaceChildren(...store.messages(key).flatMap((m) => {
    const mine = m.from === s.me;
    const li = document.createElement('li');
    li.className = 'msg ' + (mine ? 'mine' : 'theirs');
    if (m.group && !mine) {                            // in a group, show who wrote it
      const who = document.createElement('div'); who.className = 'who'; who.textContent = m.from; li.append(who);
    }
    const body = document.createElement('div');
    body.className = 'body'; body.dir = 'auto'; body.textContent = m.text;
    const meta = document.createElement('div');
    meta.className = 'meta'; meta.textContent = fmtClock(m.ts) + (mine ? (m.state === 'pending' ? '  …' : m.state === 'failed' ? '  ✗ not sent' : '  ✓') : '');
    li.append(body, meta);
    const out = [];
    if (!prev || !sameDay(prev.ts, m.ts)) {            // a label whenever the day changes
      const day = document.createElement('li'); day.className = 'day'; day.textContent = dayLabel(m.ts); out.push(day);
    }
    prev = m;
    out.push(li);
    return out;
  }));
  if (opened || nearBottom) ul.scrollTop = ul.scrollHeight;
  $('notice').textContent = s.notice;
}
