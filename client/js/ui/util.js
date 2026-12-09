// small DOM helpers shared by the UI modules
export const $ = (id) => document.getElementById(id);

// only one screen is visible at a time
export function show(id) {
  document.querySelectorAll('.view').forEach((v) => { v.hidden = v.id !== id; });
}

// the open screen lives in the URL hash so the phone's Back button works:
// '' = chat list, 'u:bob' / 'g:3' = a conversation, 'new-group' = create a group
export function currentKey() {
  try { return decodeURIComponent(location.hash.slice(1)) || null; } catch { return null; }
}
export function openChat(key) { location.hash = key ? encodeURIComponent(key) : ''; }

export const title = (key, groups = {}) =>
  key.startsWith('g:') ? ((groups[key.slice(2)] || {}).name || 'Group ' + key.slice(2)) : key.slice(2);
const sameDay = (a, b) => new Date(a).toDateString() === new Date(b).toDateString();
export const fmtClock = (ts) => (ts ? new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '');
// chat list: time for today, otherwise date + time ("Dec 8, 06:00 PM")
export const fmtTime = (ts) => {
  if (!ts) return '';
  if (sameDay(ts, Date.now())) return fmtClock(ts);
  return new Date(ts).toLocaleDateString([], { month: 'short', day: 'numeric' }) + ', ' + fmtClock(ts);
};
// separator inside a conversation: Today / Yesterday / Mon, Dec 7
export const dayLabel = (ts) => {
  if (sameDay(ts, Date.now())) return 'Today';
  if (sameDay(ts, Date.now() - 86400000)) return 'Yesterday';
  return new Date(ts).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric', year: new Date(ts).getFullYear() === new Date().getFullYear() ? undefined : 'numeric' });
};
export { sameDay };

export function setDots(status) {
  document.querySelectorAll('.dot').forEach((d) => { d.textContent = 'You: ' + status; d.className = 'dot ' + status; });
}
