// transport.js - the ONLY file that touches the WebSocket.
// Connects, reconnects with a short capped backoff, heartbeats, and reacts to
// airplane mode (online/offline events) and the tab coming back to the front.

const HB_MS = 15000;        // ping interval (server IDLE_TIMEOUT is 60s)
const CONNECT_MS = 3000;    // give up on a connect attempt that hangs
const MAX_BACKOFF = 3000;   // keep small: "shortly after" airplane mode ends

export class Transport {
  constructor({ url, codec, onStatus, onOpen, onFrame }) {
    Object.assign(this, { url, codec, onStatus, onOpen, onFrame });
    this.ws = null; this.retry = 0; this.stopped = true; this.lastRx = 0;
    this.retryT = null; this.hbT = null; this.bound = false;
    this.reconnects = 0; this.lastCloseCode = '-';
  }

  start() { this.stopped = false; this._bind(); this._open(); }

  stop() {
    this.stopped = true;
    clearTimeout(this.retryT); clearInterval(this.hbT);
    this._drop(); this.onStatus('offline');
  }

  isOpen() { return !!this.ws && this.ws.readyState === 1; }

  // returns false if the frame could not be written (caller keeps it pending)
  send(frame) {
    if (frame == null || !this.isOpen()) return false;
    try { this.ws.send(frame); return true; } catch { return false; }
  }

  _open() {
    clearTimeout(this.retryT);
    if (this.stopped || this.ws) return;          // already connecting/open
    this.onStatus(this.retry ? 'reconnecting' : 'connecting');
    let ws;
    try { ws = new WebSocket(this.url); } catch { this._down(); return; }
    if (this.codec.binary) ws.binaryType = 'arraybuffer';       // binary frames arrive as ArrayBuffer
    this.ws = ws;
    const guard = setTimeout(() => { if (this.ws === ws && ws.readyState === 0) this._kill(); }, CONNECT_MS);
    // every handler ignores sockets that are no longer the current one
    ws.onopen = () => {
      clearTimeout(guard);
      if (this.ws !== ws) return;
      this.retry = 0; this.lastRx = Date.now();
      this.onStatus('online'); this._startHb(); this.onOpen();
    };
    ws.onmessage = (e) => { if (this.ws !== ws) return; this.lastRx = Date.now(); this.onFrame(e.data); };
    ws.onclose = (e) => {
      clearTimeout(guard);
      if (this.ws !== ws) return;
      this.lastCloseCode = e && e.code !== undefined ? e.code : '-';
      // 4401 = wrong password / unknown user, 4400 = invalid username or protocol: retrying cannot help
      if (e && (e.code === 4401 || e.code === 4400)) { this.stop(); this.onStatus('auth_failed'); return; }
      this._down();
    };
    ws.onerror = () => {};                          // onclose always follows
  }

  _drop() {
    const ws = this.ws; this.ws = null;
    if (ws) { ws.onopen = ws.onmessage = ws.onclose = null; try { ws.close(); } catch {} }
  }

  _kill() { this._drop(); this._down(); }          // treat the socket as dead

  _down() {
    clearInterval(this.hbT); this.ws = null;
    if (this.stopped) return;
    this.reconnects++;
    this.onStatus('reconnecting');
    const delay = Math.min(500 * 2 ** this.retry, MAX_BACKOFF);
    this.retry++;
    clearTimeout(this.retryT);
    this.retryT = setTimeout(() => this._open(), delay);
  }

  _startHb() {
    clearInterval(this.hbT);
    if (!this.codec.heartbeat) return;
    this.hbT = setInterval(() => {
      if (Date.now() - this.lastRx > HB_MS * 2.5) return this._kill();   // silent socket = dead
      this.send(this.codec.encodePing());
    }, HB_MS);
  }

  // when the tab returns, a "open" socket may be silently dead: ping and check
  _probe() {
    if (!this.codec.heartbeat || !this.isOpen()) return;
    const t = this.lastRx;
    this.send(this.codec.encodePing());
    setTimeout(() => { if (this.ws && this.lastRx === t) this._kill(); }, 3000);
  }

  _bind() {
    if (this.bound || typeof window === 'undefined') return;
    this.bound = true;
    window.addEventListener('online', () => {
      if (this.stopped) return;
      this.retry = 0;
      if (this.isOpen()) { this._probe(); return; }   // maybe alive, maybe silently dead: check
      clearTimeout(this.retryT); this._drop(); this._open();   // discard any half-open attempt
    });
    window.addEventListener('offline', () => { if (this.ws) this._kill(); this.onStatus('offline'); });
    document.addEventListener('visibilitychange', () => {
      if (document.hidden || this.stopped) return;
      if (!this.ws) { this.retry = 0; this._open(); } else this._probe();
    });
  }
}
