// diag.js - phone connection test + latency samples for the performance section of the report.
// Connects like the chat page does (same URL, same protocols), then measures:
//   ping          : app-level ping -> pong (network + server, no database)
//   send->receipt : chat frame -> `receipt` (network + server + database write), for 3 message sizes
// It never acks messages, so it cannot swallow messages that belong to the real chat page.
import { loadCodec, uid } from './codec.js';

const $ = (id) => document.getElementById(id);
const SIZES = [16, 1024, 4000];                      // message text sizes (server max is 4000)
$('where').textContent = location.host;
try {
  $('user').value = (JSON.parse(localStorage.getItem('chat:session') || 'null') || {}).user || '';
  $('pass').value = sessionStorage.getItem('chat:pw') || '';
} catch {}
$('run').onclick = run;

const say = (t, cls = '') => { $('status').textContent = t; $('status').className = cls; };
const pct = (a, p) => a[Math.min(a.length - 1, Math.ceil(p * a.length) - 1)];
const bytes = (f) => (typeof f === 'string' ? new TextEncoder().encode(f).length : f.byteLength);

function openSocket(user, pw, codec) {
  return new Promise((resolve, reject) => {
    const url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/${encodeURIComponent(user)}?protocol=${codec.name}&token=${encodeURIComponent(pw)}`;
    const t0 = performance.now(), ws = new WebSocket(url);
    if (codec.binary) ws.binaryType = 'arraybuffer';
    const timer = setTimeout(() => { ws.close(); reject(new Error('timed out after 5 s')); }, 5000);
    ws.onopen = () => { clearTimeout(timer); setTimeout(() => resolve({ ws, ms: performance.now() - t0 }), 150); };   // let a 4401 close arrive
    ws.onerror = () => { clearTimeout(timer); reject(new Error('connection refused')); };
    ws.onclose = (e) => { if (e.code === 4401) reject(new Error('wrong username or password')); if (e.code === 4400) reject(new Error('invalid username or protocol')); };
  });
}

async function measure(proto, user, pw, peer, n, note) {
  const codec = await loadCodec(proto);
  say(`${proto}: connecting…`);
  const { ws, ms } = await openSocket(user, pw, codec);
  let waiter = null;                               // resolves with the arrival time of the reply we are waiting for
  ws.onclose = null;
  ws.onmessage = (e) => {
    const ev = codec.decode(e.data);
    if (waiter && waiter.kind === ev.kind && (ev.kind === 'pong' || ev.id === waiter.id || ev.kind === 'error')) { const w = waiter; waiter = null; w.done(ev.kind === 'error' ? null : performance.now()); }
  };
  const rows = [];
  const roundTrip = async (frame, kind, id) => {
    const got = new Promise((res) => { waiter = { kind, id, done: res }; setTimeout(() => res(undefined), 3000); });
    const t0 = performance.now(); ws.send(frame);
    const t1 = await got;
    await new Promise((r) => setTimeout(r, 25));
    return t1 ? t1 - t0 : (t1 === null ? null : undefined);   // null = server refused, undefined = lost
  };
  const stats = (test, size, frameBytes, samples, lost) => {
    samples.sort((a, b) => a - b);
    rows.push({ proto, test, size, frameBytes, n: samples.length + lost, lost, min: samples[0], avg: samples.reduce((s, x) => s + x, 0) / (samples.length || 1), p95: samples.length ? pct(samples, 0.95) : NaN, max: samples[samples.length - 1] });
  };

  let s = [], lost = 0;
  for (let i = 0; i < n; i++) { say(`${proto}: ping ${i + 1}/${n}`); const t = await roundTrip(codec.encodePing(), 'pong'); if (t === undefined || t === null) lost++; else s.push(t); }
  stats('ping', 0, bytes(codec.encodePing()), s, lost);

  if (peer) {
    for (const size of SIZES) {
      s = []; lost = 0; let refused = null, fb = 0;
      for (let i = 0; i < n && !refused; i++) {
        say(`${proto}: send→receipt ${size} B ${i + 1}/${n}`);
        const id = uid(), m = { id, to: peer, text: ('[diag] ' + i + ' ').padEnd(size, 'x') };
        const frame = codec.encodeSend(m); fb = bytes(frame);
        const t = await roundTrip(frame, 'receipt', id);
        if (t === null) refused = true; else if (t === undefined) lost++; else s.push(t);
      }
      if (refused) { say(`The server refused the test message (does the user "${peer}" exist? you cannot send to yourself).`, 'bad'); break; }
      stats('send->receipt', size, fb, s, lost);
    }
  }
  ws.close();
  return { rows, connectMs: ms };
}

async function run() {
  const user = $('user').value.trim().toLowerCase(), pw = $('pass').value, peer = $('peer').value.trim().toLowerCase();
  const n = Math.max(5, Math.min(200, +$('n').value || 20)), note = $('note').value.trim().replace(/,/g, ' ');
  if (!user || !pw) return say('Enter your username and password (the same as for the chat).', 'bad');
  $('run').disabled = true; $('result').textContent = '';
  const protos = $('proto').value === 'both' ? ['json', 'binary'] : [$('proto').value];
  const all = []; const conn = {};
  try {
    for (const p of protos) { const r = await measure(p, user, pw, peer, n, note); all.push(...r.rows); conn[p] = r.connectMs; }
  } catch (e) {
    say(`FAILED: ${e.message}. Check: same Wi-Fi as the laptop? hotspot "client isolation"? Windows firewall? server running? right password?`, 'bad');
    $('run').disabled = false; return;
  }
  const f = (x) => (Number.isFinite(x) ? x.toFixed(1) : '-');
  const table = document.createElement('table');
  table.innerHTML = '<tr><th>Proto</th><th>Test</th><th>Size</th><th>Frame B</th><th>N</th><th>Lost</th><th>Min</th><th>Avg</th><th>P95</th><th>Max</th></tr>';
  for (const r of all) {
    const tr = document.createElement('tr');
    [r.proto, r.test, r.size || '-', r.frameBytes, r.n, r.lost, f(r.min), f(r.avg), f(r.p95), f(r.max)].forEach((v) => { const td = document.createElement('td'); td.textContent = v; tr.append(td); });
    table.append(tr);
  }
  const csv = ['note,protocol,test,text_bytes,frame_bytes,n,lost,min_ms,avg_ms,p95_ms,max_ms',
    ...all.map((r) => [note, r.proto, r.test, r.size, r.frameBytes, r.n, r.lost, f(r.min), f(r.avg), f(r.p95), f(r.max)].join(','))].join('\n');
  const pre = document.createElement('pre'); pre.textContent = csv;
  const p = document.createElement('p'); p.textContent = 'Times are in ms. WebSocket connect: ' + Object.entries(conn).map(([k, v]) => `${k} ${v.toFixed(0)} ms`).join(', ') + '. Tap the box below to copy the rows for your report.';
  $('result').replaceChildren(table, p, pre);
  const lostTotal = all.reduce((s, r) => s + r.lost, 0);
  say(lostTotal ? `Done, but ${lostTotal} reply(ies) did not come back.` : 'Done: connection works, nothing lost.', lostTotal ? 'bad' : 'ok');
  $('run').disabled = false;
}
