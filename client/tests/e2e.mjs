// End-to-end test of the REAL client code (js/api.js, codec, store, transport) against the REAL server and a
// temporary SQLite database. No browser needed: Node 22+ (it has WebSocket + fetch built in) and Python with
// the project requirements.   Run from the repo root:   node client/tests/e2e.mjs
// It starts and stops (and restarts, and wipes) its own server on E2E_PORT (default 8399). Set PYTHON=... if needed.
import { spawn, execFileSync } from 'node:child_process';
import { rmSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
const mem = new Map(), ses = new Map();
globalThis.localStorage = { getItem: k => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v), removeItem: k => mem.delete(k) };
globalThis.sessionStorage = { getItem: k => ses.get(k) ?? null, setItem: (k, v) => ses.set(k, v), removeItem: k => ses.delete(k) };
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const PY = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const DB = path.join(mkdtempSync(path.join(tmpdir(), 'chat-e2e-')), 'e2e.db'), PORT = Number(process.env.E2E_PORT || 8399);
const H = `http://localhost:${PORT}`, W = `ws://localhost:${PORT}/ws/`;
const BIN = pathToFileURL(path.join(ROOT, 'protocols', 'js', 'binary_protocol.js')).href;
const sleep = ms => new Promise(r => setTimeout(r, ms));
let srv, n = 0, fails = 0;
const check = (name, c, x = '') => { console.log((c ? 'PASS ' : 'FAIL ') + name + (c ? '' : '   [' + x + ']')); if (!c) fails++; };
const boot = async () => { srv = spawn(PY, ['-m', 'scripts.start_server'], { cwd: ROOT, env: { ...process.env, ENGINE: 'real', MSG_AUTH: 'password', DB_URL: 'sqlite:///' + DB.replace(/\\/g, '/'), PORT: String(PORT), LOG_LEVEL: 'WARNING' }, stdio: 'ignore' }); await sleep(2500); };
const halt = async () => { srv.kill('SIGTERM'); await sleep(900); };
const undelivered = (u) => +execFileSync(PY, ['-c', 'import sqlite3,sys;print(sqlite3.connect(sys.argv[1]).execute("select count(*) from deliveries where recipient_id=? and delivered=0",(sys.argv[2],)).fetchone()[0])', DB, u]).toString().trim();
async function mk(u, { proto = 'json', register = true } = {}) {
  const m = await import(`../js/api.js?${u}${++n}`);
  m.configure({ apiBase: H, wsUrl: W + u, proto, binaryModule: BIN });
  const r = await m.authenticate(register ? 'register' : 'login', u, 'pw1234');
  if (!r.ok) throw new Error(u + ': ' + r.error);
  return m;
}
const texts = (x, key) => x.store.messages(key).map(m => m.text);
const mine = (x, key, from) => x.store.messages(key).filter(m => m.from === from).map(m => m.text);

rmSync(DB, { force: true }); rmSync(DB + '-wal', { force: true }); rmSync(DB + '-shm', { force: true });
await boot();
console.log('== accounts + basic delivery (JSON) ==');
const A = await mk('alice'), B = await mk('bobby'), C = await mk('carol');
await sleep(900);
check('all online', [A, B, C].every(x => x.store.state().status === 'online'));
let r = await A.authenticate('register', 'alice', 'other1');
check('duplicate username refused', !r.ok && /taken/i.test(r.error), r.error);
r = await A.authenticate('login', 'alice', 'WRONG');
check('wrong password refused', !r.ok && /wrong/i.test(r.error), r.error);
r = await A.authenticate('register', 'ab', 'pw1234');
check('too-short username refused', !r.ok, r.error);
await mk('alice', { register: false });                          // logging in again re-uses the account (replaces A's connection)
const A1 = await mk('alice', { register: false }); await sleep(600);

A1.sendMessage({ to: 'bobby', text: 'hello' }); await sleep(500);
check('bob gets it once', JSON.stringify(texts(B, 'u:alice')) === '["hello"]');
check('sender gets receipt -> sent', A1.store.messages('u:bobby')[0].state === 'sent');
check('bob acked: nothing left undelivered in the DB', undelivered('bobby') === 0, String(undelivered('bobby')));

const WEIRD = 'مرحبا "q" {x} | \\ literal \\n \\t <b>x</b>\nline2   ';
A1.sendMessage({ to: 'bobby', text: WEIRD }); await sleep(500);
check('special characters arrive exactly', texts(B, 'u:alice').at(-1) === WEIRD);

for (let i = 1; i <= 30; i++) { A1.sendMessage({ to: 'bobby', text: 'a' + i }); B.sendMessage({ to: 'alice', text: 'b' + i }); }
await sleep(2500);
const want = p => Array.from({ length: 30 }, (_, i) => p + (i + 1));
check('burst alice->bobby: 30 in order, no gap/dup', JSON.stringify(mine(B, 'u:alice', 'alice').filter(t => /^a\d+$/.test(t))) === JSON.stringify(want('a')));
check('burst bobby->alice: 30 in order, no gap/dup', JSON.stringify(mine(A1, 'u:bobby', 'bobby')) === JSON.stringify(want('b')));
check('nothing pending on either side', A1.store.pendingList().length === 0 && B.store.pendingList().length === 0);
check('nothing undelivered in the DB', undelivered('bobby') === 0 && undelivered('alice') === 0);
check('carol saw none of it (no leak)', Object.keys(C.store.state().chats).length === 0);

console.log('== airplane mode (JSON) ==');
B._test.goOffline(); await sleep(400);
check('bob shows offline', B.store.state().status === 'offline');
for (const t of ['o1', 'o2', 'o3']) A1.sendMessage({ to: 'bobby', text: t });
B.sendMessage({ to: 'alice', text: 'typed-offline-1' }); B.sendMessage({ to: 'alice', text: 'typed-offline-2' });
await sleep(1200);
check('offline sends stay pending', B.store.pendingList().length === 2);
B._test.goOnline(); await sleep(3500);
check('missed messages arrive once each, in order, by themselves', JSON.stringify(mine(B, 'u:alice', 'alice').slice(-3)) === '["o1","o2","o3"]', JSON.stringify(mine(B, 'u:alice', 'alice').slice(-4)));
check('...and count as unread', B.store.state().unread['u:alice'] >= 3);
check('messages typed offline delivered once, in order', JSON.stringify(mine(A1, 'u:bobby', 'bobby').slice(-2)) === '["typed-offline-1","typed-offline-2"]');
check('nothing pending / undelivered afterwards', B.store.pendingList().length === 0 && undelivered('bobby') === 0);

console.log('== groups ==');
let g;
try { await A1.createGroup('bad', ['bobby', 'ghost']); check('group with unknown user refused', false); } catch (e) { check('group with unknown user refused', /ghost/i.test(e.message), e.message); }
g = await A1.createGroup('team', ['bobby', 'carol']);
check('group created', /^grp_/.test(g.id) && g.members.length === 3, JSON.stringify(g));
await sleep(9500);                                               // members learn about it by polling
check('members discover the group (no live notification in the server)', !!B.store.group(g.id) && !!C.store.group(g.id));
A1.sendMessage({ group: g.id, text: 'g1' }); await sleep(600);
const gm = x => texts(x, 'g:' + g.id);
check('both members get g1 once', JSON.stringify(gm(B)) === '["g1"]' && JSON.stringify(gm(C)) === '["g1"]');
C._test.goOffline(); await sleep(300);
A1.sendMessage({ group: g.id, text: 'g2' }); await sleep(350); B.sendMessage({ group: g.id, text: 'g3' }); await sleep(700);
C._test.goOnline(); await sleep(3500);
check('offline member catches up on group: once, in order', JSON.stringify(gm(C)) === '["g1","g2","g3"]', JSON.stringify(gm(C)));
check('group messages never in one-to-one logs', B.store.messages('u:carol').length === 0 && !JSON.stringify(B.store.state().chats['u:alice']).includes('g2'));
const D = await mk('daniel'); await sleep(600);
D.sendMessage({ group: g.id, text: 'intruder' }); await sleep(700);
check('non-member send is refused and marked failed', D.store.messages('g:' + g.id)[0]?.state === 'failed' && /member/i.test(D.store.state().notice), D.store.state().notice);
check('members never see it', !gm(A1).includes('intruder'));
A1.sendMessage({ to: 'nobody', text: 'x' }); await sleep(600);
check('message to an unknown user fails with a reason', A1.store.messages('u:nobody')[0]?.state === 'failed' && /nobody/i.test(A1.store.state().notice), A1.store.state().notice);
check('over-long message refused locally', A1.sendMessage({ to: 'bobby', text: 'x'.repeat(4001) }) === null && /too long/i.test(A1.store.state().notice));

console.log('== second device ==');
mem.delete('chat:v2:alice');
const A2 = await mk('alice', { register: false }); await sleep(2500);
check('new device: full 1:1 history from the database', A2.store.messages('u:bobby').length === A1.store.messages('u:bobby').length && A2.store.messages('u:bobby').length > 60, String(A2.store.messages('u:bobby').length));
check('new device: group + its messages', A2.store.group(g.id)?.name === 'team' && texts(A2, 'g:' + g.id).join() === 'g1,g2,g3');
check('new device: history is not "unread"', Object.keys(A2.store.state().unread).length === 0);
check('same order on both devices', JSON.stringify(texts(A2, 'u:bobby')) === JSON.stringify(texts(A1, 'u:bobby')));
A2.stop();

console.log('== binary protocol ==');
const E = await mk('erin', { proto: 'json' }), F = await mk('frank', { proto: 'binary' }); await sleep(900);
check('binary client connected', F.store.state().status === 'online' && F.debugInfo().protocol === 'binary');
E.sendMessage({ to: 'frank', text: WEIRD }); await sleep(500);
F.sendMessage({ to: 'erin', text: 'from binary ✓' }); await sleep(500);
check('json -> binary: exact text', texts(F, 'u:erin')[0] === WEIRD);
check('binary -> json: exact text', mine(E, 'u:frank', 'frank')[0] === 'from binary ✓');
check('binary client got receipt', F.store.messages('u:erin').find(m => m.from === 'frank').state === 'sent');
for (let i = 1; i <= 20; i++) F.sendMessage({ to: 'erin', text: 'bin' + i });
await sleep(1500);
check('binary burst of 20 ordered, once each', JSON.stringify(mine(E, 'u:frank', 'frank').slice(1)) === JSON.stringify(Array.from({ length: 20 }, (_, i) => 'bin' + (i + 1))));
check('binary acks reached the server', undelivered('erin') === 0 && undelivered('frank') === 0);
F._test.goOffline(); await sleep(300); E.sendMessage({ to: 'frank', text: 'while-binary-offline' }); await sleep(500); F._test.goOnline(); await sleep(3500);
check('binary airplane-mode catch-up', texts(F, 'u:erin').at(-1) === 'while-binary-offline');

console.log('== server restart, database kept ==');
const lastB = texts(B, 'u:alice').length;
await halt();
check('clients notice the server is gone', [A1, B].every(x => x.store.state().status !== 'online'));
A1.sendMessage({ to: 'bobby', text: 'sent-while-server-down' }); await sleep(500);
check('message stays pending while the server is down', A1.store.pendingList().length === 1);
await boot(); await sleep(5000);
check('clients reconnect by themselves', [A1, B, C, E, F].every(x => x.store.state().status === 'online'), [A1, B].map(x => x.store.state().status).join());
check('pending message delivered once after restart', texts(B, 'u:alice').filter(t => t === 'sent-while-server-down').length === 1 && A1.store.pendingList().length === 0);
check('no earlier message lost or doubled', texts(B, 'u:alice').length === lastB + 1);

console.log('== stale cache is reconciled with the server ==');
const ghost = JSON.parse(mem.get('chat:v2:bobby'));
ghost.chats['u:alice'].push({ id: 'ghost-1', from: 'alice', to: 'bobby', group: null, text: 'ghost from a wiped database', ts: Date.now() - 86400000, rx: Date.now() - 86400000, state: 'received' });
mem.set('chat:v2:bobby', JSON.stringify(ghost));
B.stop();
const B2 = await mk('bobby', { register: false }); await sleep(2500);
check('cached message the server does not have is dropped', !texts(B2, 'u:alice').includes('ghost from a wiped database'));
check('real history kept', texts(B2, 'u:alice').includes('o2'));
B2.stop();

console.log('== database wiped (new server, old browser) ==');
await halt(); for (const s of ['', '-wal', '-shm']) rmSync(DB + s, { force: true });
await boot(); await sleep(5000);
check('old login is refused -> back to login screen', A1.store.state().status === 'auth_failed' || A1._test.closeCode() === 4401, A1.store.state().status + ' ' + A1._test.closeCode());
A1.stop();
const A3 = await mk('alice'); const B3 = await mk('bobby'); await sleep(800);
check('re-registering the same name starts with an empty history', A3.store.messages('u:bobby').length === 0 && B3.store.messages('u:alice').length === 0);
A3.sendMessage({ to: 'bobby', text: 'fresh' }); await sleep(600);
check('new messages appear at the bottom on both sides', texts(B3, 'u:alice').at(-1) === 'fresh' && texts(A3, 'u:bobby').at(-1) === 'fresh');

await halt();
console.log(fails ? `\n${fails} FAILED` : '\nALL PASSED'); process.exit(fails ? 1 : 0);
