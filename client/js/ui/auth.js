// ui/auth.js - login / register screen
import { authenticate, quickJoin, savedUser, savedProtocol, setProtocol } from '../api.js';
import { $ } from './util.js';

const NAME_RE = /^[a-z0-9_.-]{3,32}$/;        // the server's rule; usernames are case-insensitive, stored lower-case

export function setAuthError(text) { $('authError').textContent = text; }

export function initAuth({ dev, onDone }) {
  let mode = 'login';
  const form = $('authForm'), btn = $('authBtn'), pass = form.elements.pass, proto = $('protoSel');
  const tabs = document.querySelectorAll('.tab');

  form.elements.user.value = savedUser();
  proto.value = new URLSearchParams(location.search).get('protocol') || savedProtocol();
  setProtocol(proto.value);
  proto.onchange = () => setProtocol(proto.value);

  tabs.forEach((t) => {
    t.onclick = () => {
      mode = t.dataset.mode;
      tabs.forEach((x) => x.classList.toggle('active', x === t));
      btn.textContent = mode === 'login' ? 'Log in' : 'Create account';
      pass.autocomplete = mode === 'login' ? 'current-password' : 'new-password';
      setAuthError('');
    };
  });

  form.onsubmit = async (e) => {
    e.preventDefault();
    const user = form.elements.user.value.trim().toLowerCase(), password = pass.value;
    if (!NAME_RE.test(user)) return setAuthError('Username: 3-32 letters, digits, _ . or -');
    if (!password) return setAuthError('Enter your password');
    if (mode === 'register' && password.length < 4) return setAuthError('Password must be at least 4 characters');
    btn.disabled = true; setAuthError('');
    const r = await authenticate(mode, user, password);
    btn.disabled = false;
    if (!r.ok) return setAuthError(r.error);       // e.g. "Wrong username or password"
    pass.value = '';
    onDone();
  };

  // no-password join for development; only visible with ?dev=1, and only works if the server runs with MSG_AUTH=open
  const quick = $('quickBtn');
  quick.hidden = !dev;
  quick.onclick = () => {
    const user = form.elements.user.value.trim().toLowerCase();
    if (!NAME_RE.test(user)) return setAuthError('Type a username first');
    quickJoin(user); onDone();
  };
}
