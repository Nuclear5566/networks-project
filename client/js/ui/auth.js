// ui/auth.js - login / register screen
import { authenticate, quickJoin } from '../api.js';
import { $ } from './util.js';

const NAME_RE = /^[A-Za-z0-9_.-]{2,20}$/;     // must match the server's rule

export function setAuthError(text) { $('authError').textContent = text; }

export function initAuth({ dev, onDone }) {
  let mode = 'login';
  const form = $('authForm'), btn = $('authBtn'), pass = form.elements.pass;
  const tabs = document.querySelectorAll('.tab');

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
    const user = form.elements.user.value.trim(), password = pass.value;
    if (!NAME_RE.test(user)) return setAuthError('Username: 2-20 letters, digits, _ . or -');
    if (!password) return setAuthError('Enter your password');
    btn.disabled = true; setAuthError('');
    const r = await authenticate(mode, user, password);
    btn.disabled = false;
    if (!r.ok) return setAuthError(r.error);       // e.g. "Wrong username or password"
    pass.value = '';
    onDone();
  };

  // no-password join for development; only visible with ?dev=1 or ?proto=legacy
  const quick = $('quickBtn');
  quick.hidden = !dev;
  quick.onclick = () => {
    const user = form.elements.user.value.trim();
    if (!NAME_RE.test(user)) return setAuthError('Type a username first');
    quickJoin(user); onDone();
  };
}
