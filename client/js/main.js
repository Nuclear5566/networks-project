// main.js - decides which screen is visible. URL options:
//   ?protocol=json|binary   which application-layer protocol to use (also selectable on the login screen)
//   ?dev=1                  show "quick join" (no password; only with the server running MSG_AUTH=open)
//   ?ws=ws://host:port/ws/alice  /  ?api=http://host:port   when the page is not served by the server
import * as api from './api.js';
import { BUILD } from './build.js';
import { initAuth, setAuthError } from './ui/auth.js';
import { initList, renderList } from './ui/chatList.js';
import { initChat, renderChat } from './ui/chat.js';
import { initNewGroup, enterNewGroup } from './ui/newGroup.js';
import { show, currentKey, setDots } from './ui/util.js';

const { store } = api;
const q = new URLSearchParams(location.search);
api.configure({ wsUrl: q.get('ws') || undefined, apiBase: q.get('api') || '' });

let noticeT = null, inGroupScreen = false;

function render() {
  const s = store.state();
  if (s.status === 'auth_failed') {                   // server rejected our token
    const code = api.debugInfo().lastCloseCode;          // 4400 = invalid username/protocol, 4401 = wrong or expired login
    location.hash = ''; api.logout();                    // also leave the old chat's URL
    setAuthError(code === 4400 ? 'The server rejected the connection (invalid username or protocol)' : 'Session expired, please log in again');
    return;
  }
  setDots(s.status);
  if (!s.me) { show('auth'); return; }
  const key = currentKey();
  if (key === 'new-group') {
    show('groupView');
    if (!inGroupScreen) { inGroupScreen = true; enterNewGroup(store); }   // reset the form only on entry
  } else if (key) { inGroupScreen = false; show('chatView'); renderChat(s, key, store); }
  else { inGroupScreen = false; show('listView'); renderList(s, store); }
  if (s.notice && !noticeT) noticeT = setTimeout(() => { noticeT = null; store.setNotice(''); }, 4000);
}

function route() {                                    // runs when the screen changes
  store.setOpen(store.state().me ? currentKey() : null);
  render();
}

store.subscribe(render);

// ---- debug panel: tap the status badge (or the version on the login screen) ----
const dbg = document.getElementById('debug');
function drawDebug() {
  if (dbg.hidden) return;
  const i = api.debugInfo();
  document.getElementById('debugText').textContent = Object.entries(i).map(([k, v]) => k.padEnd(14) + ' ' + v).join('\n');
}
function toggleDebug() { dbg.hidden = !dbg.hidden; drawDebug(); }
document.querySelectorAll('.dot, #build').forEach((el) => { el.onclick = toggleDebug; });
document.getElementById('dbgClose').onclick = toggleDebug;
document.getElementById('dbgReset').onclick = () => {          // wipe this browser's saved chats/session and start clean
  try { localStorage.clear(); sessionStorage.clear(); } catch {}
  location.hash = ''; location.reload();
};
setInterval(drawDebug, 1000);
document.getElementById('build').textContent = 'version ' + BUILD;
window.addEventListener('hashchange', route);
initAuth({ dev: q.has('dev'), onDone: route });
initList({ store, onLogout: () => { location.hash = ''; api.logout(); } });
initChat();
initNewGroup();

const sess = api.resume();
if (sess) api.start(sess.user, { password: sess.password || undefined });
else if (q.get('user')) api.quickJoin(q.get('user'));   // ?user=alice shortcut for development
route();
