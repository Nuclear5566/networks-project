// Temporary test harness (step 4 replaces it with js/ui/*).
// URL options:  ?user=alice  auto-join   ?proto=legacy  talk to today's server.py
//               ?ws=ws://host:port/ws/alice  override the socket URL
import { start, sendMessage, store } from './api.js';

const $ = (id) => document.getElementById(id);
const q = new URLSearchParams(location.search);

function join(user) {
  $('login').hidden = true; $('chat').hidden = false; $('me').textContent = user;
  store.subscribe(render);
  start(user, { proto: q.get('proto') || 'v1', wsUrl: q.get('ws') || undefined });
}

$('loginForm').onsubmit = (e) => { e.preventDefault(); const u = $('user').value.trim(); if (u) join(u); };
$('sendForm').onsubmit = (e) => {
  e.preventDefault();
  const to = $('to').value.trim(), text = $('text').value;      // text is sent untouched
  if (!to || !text) return;
  sendMessage({ to, text });
  $('text').value = '';
};
if (q.get('user')) join(q.get('user'));

function render() {
  const s = store.state();
  $('status').textContent = s.status;
  $('status').className = 'dot ' + s.status;
  $('notice').textContent = s.notice;
  const all = Object.values(s.chats).flat().sort((a, b) => (a.seq && b.seq ? a.seq - b.seq : a.ts - b.ts));
  const log = $('log'); log.textContent = '';
  for (const m of all) {
    const li = document.createElement('li');
    li.className = m.from === s.me ? 'mine' : '';
    li.dir = 'auto';
    li.textContent = `${m.from} → ${m.group ? '#' + m.group : m.to} ${m.state === 'pending' ? '…' : '✓'}\n${m.text}`;   // textContent, never innerHTML
    log.appendChild(li);
  }
  log.scrollTop = log.scrollHeight;
}
