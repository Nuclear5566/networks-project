// ui/newGroup.js - create a group: a name + at least 2 other members (3 including you)
import { createGroup, loadUsers } from '../api.js';
import { $, openChat } from './util.js';

const NAME_RE = /^[a-z0-9_.-]{3,32}$/;
let selected = new Set(), known = [], me = null;

const setErr = (t) => { $('groupError').textContent = t; };

function drawMembers() {
  const names = [...new Set([...known, ...selected])].sort();
  $('memberList').replaceChildren(...names.map((n) => {
    const label = document.createElement('label'); label.className = 'member';
    const box = document.createElement('input'); box.type = 'checkbox'; box.checked = selected.has(n);
    box.onchange = () => { if (box.checked) selected.add(n); else selected.delete(n); $('selectedCount').textContent = selected.size; };
    const span = document.createElement('span'); span.textContent = n;
    label.append(box, span);
    return label;
  }));
  $('selectedCount').textContent = selected.size;
}

// called once each time the screen is opened
export async function enterNewGroup(store) {
  me = store.state().me; selected = new Set(); known = [];
  $('groupName').value = ''; setErr(''); drawMembers();
  known = await loadUsers();                          // optional list; typing a name always works
  drawMembers();
}

export function initNewGroup() {
  $('groupBackBtn').onclick = () => openChat(null);
  $('addMemberForm').onsubmit = (e) => {
    e.preventDefault();
    const n = $('memberInput').value.trim().toLowerCase();
    if (!n) return;
    if (!NAME_RE.test(n)) return setErr('Invalid username');
    if (n === me) return setErr('You are added automatically');
    setErr(''); selected.add(n); $('memberInput').value = ''; drawMembers();
  };
  $('groupForm').onsubmit = async (e) => {
    e.preventDefault();
    const name = $('groupName').value.trim();
    if (!name) return setErr('Give the group a name');
    if (selected.size < 2) return setErr('Pick at least 2 other members (3 including you)');
    const btn = $('createGroupBtn'); btn.disabled = true; setErr('');
    try {
      const g = await createGroup(name, [...selected]);
      openChat('g:' + g.id);                          // straight into the new group
    } catch (err) { setErr(err.message); } finally { btn.disabled = false; }
  };
}
