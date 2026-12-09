// diag.js - phone connection test + round-trip latency samples for the performance section.
// URL options: ?proto=legacy (today's server), same as the chat page.
import { codecs, uid } from './codec.js';

const $ = (id) => document.getElementById(id);
const q = new URLSearchParams(location.search);
const proto = q.get('proto') || 'v1';
const codec = codecs[proto] || codecs.v1;
const SIZES = [16, 1024, 8192];                    // message sizes in bytes
$('where').textContent = `${location.host}  (protocol: ${proto})`;
$('run').onclick = run;

const say = (t, cls = '') => { $('status').textContent = t; $('status').className = cls; };
const pct = (a, p) => a[Math.min(a.length - 1, Math.ceil(p * a.length) - 1)];

function openSocket(user) {
  return new Promise((resolve, reject) => {
    const url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/${user}`;
    const t0 = performance.now(), ws = new WebSocket(url);
    const timer = setTimeout(() => { ws.close(); reject(new Error('timed out after 5 s')); }, 5000);
    ws.onopen = () => { clearTimeout(timer); resolve({ ws, ms: performance.now() - t0 }); };
    ws.onerror = () => { clearTimeout(timer); reject(new Error('connection refused')); };
  });
}

async function run() {
  $('run').disabled = true; $('result').textContent = '';
  const n = Math.max(5, Math.min(200, +$('n').value || 20));
  const user = 'diag-' + Math.random().toString(36).slice(2, 8);
  let conn;
  say('Connecting…');
  try { conn = await openSocket(user); }
  catch (e) {
    say(`FAILED: cannot open the WebSocket (${e.message}). Check: same Wi-Fi as the laptop? Hotspot "client isolation"? Windows firewall? Is the server running?`, 'bad');
    $('run').disabled = false; return;
  }
  const { ws } = conn;
  let waiter = null;                               // resolves when the message we are waiting for comes back
  ws.onmessage = (e) => {
    const ev = codec.decode(e.data);
    if (ev.kind === 'message' && waiter && ev.msg.text === waiter.text) { const w = waiter; waiter = null; w.done(performance.now()); }
  };

  const rows = [];
  for (const size of SIZES) {
    const rtt = []; let lost = 0;
    for (let i = 0; i < n; i++) {
      say(`Testing ${size} B messages… ${i + 1}/${n}`);
      const text = ('D' + i + ':').padEnd(size, 'x');
      const got = new Promise((res) => { waiter = { text, done: res }; setTimeout(() => res(null), 3000); });
      const t0 = performance.now();
      ws.send(codec.encodeSend({ id: uid(), to: user, group: null, text, ts: Date.now() }));   // to ourselves
      const t1 = await got;
      if (t1 === null) lost++; else rtt.push(t1 - t0);
      await new Promise((r) => setTimeout(r, 30));
    }
    rtt.sort((a, b) => a - b);
    rows.push({ size, n, lost, min: rtt[0], avg: rtt.reduce((s, x) => s + x, 0) / (rtt.length || 1), p95: rtt.length ? pct(rtt, 0.95) : NaN, max: rtt[rtt.length - 1] });
  }
  ws.close();

  const f = (x) => (Number.isFinite(x) ? x.toFixed(1) : '-');
  const note = $('note').value.trim().replace(/,/g, ' ');
  const table = document.createElement('table');
  table.innerHTML = '<tr><th>Size</th><th>N</th><th>Lost</th><th>Min ms</th><th>Avg ms</th><th>P95 ms</th><th>Max ms</th></tr>';
  for (const r of rows) {
    const tr = document.createElement('tr');
    [`${r.size} B`, r.n, r.lost, f(r.min), f(r.avg), f(r.p95), f(r.max)].forEach((v) => { const td = document.createElement('td'); td.textContent = v; tr.append(td); });
    table.append(tr);
  }
  const csv = ['note,protocol,size_bytes,n,lost,min_ms,avg_ms,p95_ms,max_ms',
    ...rows.map((r) => [note, proto, r.size, r.n, r.lost, f(r.min), f(r.avg), f(r.p95), f(r.max)].join(','))].join('\n');
  const pre = document.createElement('pre'); pre.textContent = csv;
  $('result').replaceChildren(table, Object.assign(document.createElement('p'), { textContent: `WebSocket connect time: ${conn.ms.toFixed(0)} ms. Tap the box below to copy the rows for your report.` }), pre);
  const lostTotal = rows.reduce((s, r) => s + r.lost, 0);
  say(lostTotal ? `Done, but ${lostTotal} message(s) did not come back.` : 'Done: connection works, no message lost.', lostTotal ? 'bad' : 'ok');
  $('run').disabled = false;
}
