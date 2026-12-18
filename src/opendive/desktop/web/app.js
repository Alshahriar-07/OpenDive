/* Opendive Desktop UI — vanilla JS, no build step. Talks to the local server only. */
(() => {
'use strict';

// ------------------------------------------------------------------ helpers
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k === 'html') el.innerHTML = v;
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (k === 'value') el.value = v;
      else if (k === 'checked') el.checked = !!v;
      else if (k === 'disabled') el.disabled = !!v;
      else if (k === 'selected') el.selected = !!v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else el.setAttribute(k, v === true ? '' : String(v));
    }
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

function icon(name, size) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  if (size) { svg.setAttribute('width', size); svg.setAttribute('height', size); }
  const use = document.createElementNS(ns, 'use');
  use.setAttribute('href', '#i-' + name);
  svg.append(use);
  return svg;
}

const TOKEN = (() => {
  const params = new URLSearchParams(location.search);
  const t = params.get('token') || '';
  if (t) { params.delete('token'); const q = params.toString(); history.replaceState(null, '', location.pathname + (q ? '?' + q : '')); }
  return t;
})();

async function apiGet(path) {
  const res = await fetch(path, { headers: { 'X-Opendive-Token': TOKEN } });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}
async function apiPost(path, body) {
  const res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Opendive-Token': TOKEN }, body: JSON.stringify(body || {}) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.ok === false) throw new Error(data.error || data.detail || `Request failed (${res.status})`);
  return data;
}

// -------------------------------------------------------------------- state
const S = {
  snap: null,
  settings: {},
  providers: [],
  keysSaved: [],
  tested: {},
  displays: [],
  windows: [],
  hotkeyNotes: [],
  ws: null,
  wsOpen: false,
  view: 'chat',
  tab: 'general',
  chat: [],
  chatDraft: null,
  workflows: [],
  workflowRuns: [],
  provEdit: null,
  mcp: null,
  mcpToken: null,
  mcpNew: { name: '', preset: 'read' },
  mcpEdit: null,
  wfEdit: null,
  activityCount: 0,
  lastLiveEls: { user: null, agent: null },
  gateEl: null,
  confirm: null,
  confirmTimer: null,
  mic: { stream: null, ctx: null, source: null, node: null, mode: null },
  // Live Voice Mode microphone state from the engine (voice_state.py).
  micState: { state: 'OFF', live: false, wanted: false, error: null, detail: '' },
  ptt: false,
  liveStarting: false,
  recordingShortcut: null,
  drafts: { keys: {} },
  models: { init: false, vendor: null, draftModel: '', list: [], error: null, loading: false },
  voices: [],
  overlay: { on: true },
  conn: null,
};

const MODE_LABEL = { 'dry-run': 'dry run', 'guide': 'guide', 'drive': 'drive' };

function send(obj) {
  if (S.ws && S.ws.readyState === 1) { S.ws.send(JSON.stringify(obj)); return true; }
  return false;
}

// ------------------------------------------------------------------- toasts
function toast(kind, text, opts = {}) {
  const host = $('#toasts');
  const icons = { error: 'alert', ok: 'check', warn: 'alert', info: 'info' };
  const el = h('div', { class: 'toast ' + kind });
  el.append(icon(icons[kind] || 'info'));
  const body = h('div', { class: 'toast-text' }, text);
  if (opts.action) {
    const btn = h('button', { class: 'toast-action', style: { marginLeft: '6px' }, text: opts.action.label, onclick: () => { opts.action.run(); remove(); } });
    body.append(btn);
  }
  el.append(body);
  const close = h('button', { title: 'Dismiss', text: '×', onclick: () => remove() });
  el.append(close);
  host.append(el);
  let timer = setTimeout(remove, opts.timeout || (kind === 'error' ? 9000 : 4500));
  function remove() { clearTimeout(timer); el.remove(); }
  host.addEventListener('mouseenter', () => clearTimeout(timer), { once: false });
  return el;
}

function markSaved(text) {
  const tag = $('#savedTag');
  tag.lastChild.textContent = ' ' + (text || 'Saved');
  tag.classList.add('on');
  clearTimeout(markSaved._t);
  markSaved._t = setTimeout(() => tag.classList.remove('on'), 1800);
}

// ------------------------------------------------------------- generic dialog
function dialog(opts) {
  return new Promise((resolve) => {
    const layer = $('#dialogLayer');
    $('#dialogTitle').textContent = opts.title || '';
    $('#dialogText').textContent = opts.text || '';
    const note = $('#dialogNote');
    if (opts.note) { note.style.display = 'block'; note.textContent = opts.note; } else note.style.display = 'none';
    const iconBox = $('#dialogIcon');
    iconBox.className = 'modal-icon' + (opts.danger ? ' danger' : '');
    iconBox.replaceChildren(icon(opts.icon || (opts.danger ? 'alert' : 'shield')));
    const okBtn = $('#dialogOk');
    const cancelBtn = $('#dialogCancel');
    okBtn.textContent = opts.okText || 'Confirm';
    okBtn.className = 'btn ' + (opts.danger ? 'danger' : 'primary');
    cancelBtn.textContent = opts.cancelText || 'Cancel';
    cancelBtn.style.display = opts.hideCancel ? 'none' : '';
    layer.classList.add('on');
    okBtn.focus();
    const close = (value) => {
      layer.classList.remove('on');
      okBtn.onclick = null; cancelBtn.onclick = null; layer.onclick = null;
      document.removeEventListener('keydown', onKey, true);
      resolve(value);
    };
    const onKey = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(false); }
      else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); close(true); }
    };
    document.addEventListener('keydown', onKey, true);
    okBtn.onclick = () => close(true);
    cancelBtn.onclick = () => close(false);
    layer.onclick = (e) => { if (e.target === layer) close(false); };
  });
}

// ------------------------------------------------------------ settings saving
async function saveSettings(patch, opts = {}) {
  let r;
  try {
    r = await apiPost('/api/settings', { settings: patch });
  } catch (err) {
    toast('error', err.message);
    throw err;
  }
  S.settings = r.settings;
  if (S.snap) S.snap.settings = r.settings;
  if (Array.isArray(r.hotkey_notes)) { S.hotkeyNotes = r.hotkey_notes; if (S.snap) S.snap.hotkey_notes = r.hotkey_notes; }
  updateTopbar();
  markSaved(r.brain_restarting ? 'Applying…' : 'Saved');
  if (r.brain_restarting) toast('info', 'Opendive is applying the change and restarting its brain…');
  if (opts.note) toast('ok', opts.note);
  return r;
}

function effectiveMode() {
  const s = S.settings;
  let mode = s.mode || 'dry-run';
  if (s.provider === 'fake') return mode === 'guide' ? 'guide' : 'dry-run';
  if (mode === 'drive' && !s.drive_consent) return 'dry-run';
  return mode;
}

async function requestConsent() {
  const ok = await dialog({
    title: 'Allow Opendive to control this PC?',
    text: 'Drive mode moves the real mouse, clicks, scrolls and types in your apps. Opendive asks before sensitive actions when Confirmations are on. Press Stop, press Esc twice, use the emergency shortcut, or move the mouse yourself to take back control.',
    okText: 'Allow computer control',
    cancelText: 'Not now',
    icon: 'pointer',
    note: 'You can turn this off at any time in Settings → Safety & Permissions.',
  });
  return !!ok;
}

async function setMode(mode) {
  if (mode === 'drive' && !S.settings.drive_consent) {
    if (!(await requestConsent())) { renderModeUI(); return; }
    try {
      await saveSettings({ mode: 'drive', drive_consent: true }, { note: 'Drive mode is on. Opendive can now control this PC.' });
    } catch (e) { /* toasted */ }
    renderModeUI(); if (S.view === 'settings') renderSettings();
    return;
  }
  try {
    await saveSettings({ mode });
  } catch (e) { /* toasted */ }
  renderModeUI(); if (S.view === 'settings') renderSettings();
}

// ------------------------------------------------------------------- updates
function applySnapshot(snap) {
  S.snap = snap;
  S.settings = snap.settings || {};
  S.providers = snap.providers || [];
  S.keysSaved = snap.keys_saved || [];
  S.tested = snap.tested || {};
  S.displays = snap.displays || [];
  S.windows = snap.windows || [];
  S.hotkeyNotes = snap.hotkey_notes || [];
  if (!S.models.init) { S.models.vendor = S.settings.provider; S.models.draftModel = S.settings.model || ''; S.models.init = true; }
  S.liveStarting = false;
  if (snap.mic) S.micState = { state: snap.mic.state || 'OFF', live: !!snap.mic.live, wanted: !!snap.mic.wanted, error: snap.mic.error || null, detail: snap.mic.detail || '' };
  S.chat = snap.chat || [];
  S.workflows = snap.workflows || [];
  S.workflowRuns = snap.workflow_runs || [];
  S.mcp = snap.mcp || null;
  if (S.snap.version && $('#verTag')) $('#verTag').textContent = 'v' + String(S.snap.version).replace(/^v/, '');
  updateConn();
  updateTopbar();
  renderModeUI();
  renderTasks();
  updateStateLine();
  updateLiveUI();
  renderChat();
  renderWorkflows();
  renderMcp();
  if (S.view === 'settings') renderSettings();
}

async function refreshState() {
  try { applySnapshot(await apiGet('/api/state')); } catch (e) { /* ignore */ }
}

function updateConn() {
  const pill = $('#connPill'), label = $('#connLabel'), sub = $('#connSub');
  const snap = S.snap || {};
  const s = S.settings;
  let cls = 'conn', text = 'Starting…', detail = 'Connecting to Opendive';
  if (snap.connected) {
    cls = 'conn ok'; text = 'Connected';
    const p = S.providers.find(x => x.id === s.provider);
    const conn = S.conn || {};
    const provName = p ? p.name : (conn.provider || s.provider || '');
    const dec = s.decider === 'local' || !s.decider ? 'offline checker' : s.decider;
    detail = `${provName} · ${dec}`;
  } else if (snap.status === 'error') {
    cls = 'conn err'; text = "Can't reach Opendive"; detail = String(snap.error || 'Check settings').split('\n')[0].slice(0, 80);
  } else if (snap.status === 'starting') {
    cls = 'conn start'; text = 'Starting…'; detail = s.provider ? `Preparing ${s.provider}` : 'Connecting to Opendive';
  }
  if (S.ws && !S.wsOpen && snap.connected) { cls = 'conn warn'; text = 'Interface offline'; detail = 'Reconnecting to the app…'; }
  pill.className = cls;
  label.textContent = text;
  sub.textContent = detail;
  $('#providerTag').textContent = (s.provider || '—');
}

function updateTopbar() {
  const s = S.settings;
  const p = S.providers.find(x => x.id === s.provider);
  const summary = $('#activeSummary');
  if (p) {
    const model = s.provider === 'fake' ? 'scripted demo' : (s.model || 'no model');
    summary.textContent = `${p.name} · ${model}`;
  } else summary.textContent = s.provider ? `${s.provider} · ${s.model || ''}` : 'No provider configured';
  const eff = effectiveMode();
  const chip = $('#modeChip');
  chip.textContent = MODE_LABEL[eff] || eff;
  chip.className = 'chip mono' + (eff === 'drive' ? ' err' : eff === 'guide' ? ' accent' : ' teal');
  const d = chip.previousElementSibling;
  if (d) d.textContent = '·';
  const vc = $('#voiceChip');
  const sttOn = s.stt && s.stt !== 'off';
  const liveOn = !!s.live_provider;
  if (sttOn || liveOn || (s.provider && s.provider !== 'fake' && !providerReady(s))) {
    vc.style.display = '';
    if (s.provider && s.provider !== 'fake' && !providerReady(s)) { vc.className = 'chip warn'; vc.textContent = 'Add an API key to run tasks'; }
    else if (sttOn) { vc.className = 'chip teal'; vc.textContent = 'Voice input on'; }
    else { vc.className = 'chip accent'; vc.textContent = 'Live voice ready'; }
  } else vc.style.display = 'none';
  const ot = $('#overlayToggleText');
  ot.textContent = s.overlay ? 'Overlay on' : 'Overlay off';
  $('#overlayToggle').classList.toggle('on', !!s.overlay);
  const cs = $('#chatSummary'), cm = $('#chatModeChip');
  if (cs) cs.textContent = p ? `${p.name} · ${s.provider === 'fake' ? 'scripted demo' : (s.model || 'no model')}` : 'Tell Opendive what to do on this PC';
  if (cm) { cm.textContent = MODE_LABEL[eff] || eff; cm.className = 'chip mono' + (eff === 'drive' ? ' err' : eff === 'guide' ? ' accent' : ' teal'); }
  // greeting
  const hour = new Date().getHours();
  $('#greeting').textContent = hour < 5 ? 'Working late' : hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  updateLiveUI();
}

function providerReady(s) {
  const p = S.providers.find(x => x.id === s.provider);
  if (!p) return false;
  if (p.scripted || p.needs_codex || !p.key_env) return true;
  return S.keysSaved.includes(p.key_env);
}

function renderModeUI() {
  const eff = effectiveMode();
  $$('#modeSeg button').forEach(b => b.classList.toggle('on', b.dataset.mode === (S.settings.mode || 'dry-run')));
  $('#modeSeg button[data-mode="drive"]').title = S.settings.drive_consent ? 'Real mouse and keyboard control' : 'Real control — asks for your permission first';
  const chip = $('#modeChip');
  if (chip) { chip.textContent = MODE_LABEL[eff] || eff; chip.className = 'chip mono' + (eff === 'drive' ? ' err' : eff === 'guide' ? ' accent' : ' teal'); }
}

function updateStateLine() {
  const label = (S.snap && S.snap.label) || 'Idle';
  const busy = ['Thinking', 'Working', 'Acting', 'Verifying'].includes(label);
  for (const [lineId, textId] of [['#stateLine', '#stateText'], ['#chatStateLine', '#chatStateText']]) {
    const line = $(lineId), text = $(textId);
    if (line) line.className = 'state-line' + (busy ? ' busy' : '');
    if (text) text.textContent = label;
  }
  for (const id of ['#stopBtn', '#chatStopBtn']) {
    const stopBtn = $(id);
    if (!stopBtn) continue;
    stopBtn.classList.toggle('stop-live', busy);
    stopBtn.classList.toggle('danger', !busy);
  }
}

// ------------------------------------------------------------------ activity
const EV_ICON = { user: 'user', agent: 'bot', cmd: 'cmd', thinking: 'spark', stop: 'stop', error: 'alert' };

function clearEmptyActivity() {
  const empty = $('#activityEmpty');
  if (empty) empty.remove();
}

function scrollActivity() {
  const list = $('#activityList');
  const near = list.scrollHeight - list.scrollTop - list.clientHeight < 140;
  if (near) list.scrollTop = list.scrollHeight;
}

function pruneActivity() {
  const list = $('#activityList');
  while (list.children.length > 90) list.removeChild(list.firstElementChild);
}

function appendEvent(cls, ico, text, meta) {
  if (cls !== 'thinking' && S.gateEl) { S.gateEl.remove(); S.gateEl = null; }
  clearEmptyActivity();
  const list = $('#activityList');
  const ev = h('div', { class: 'ev ' + cls });
  ev.append(h('div', { class: 'ev-ico' }, icon(ico)));
  const body = h('div', { class: 'ev-body' });
  body.append(h('div', { class: 'ev-text', text }));
  ev.append(body);
  if (meta) body.append(meta);
  list.append(ev);
  pruneActivity();
  scrollActivity();
  return ev;
}

function addThinking(text) {
  clearEmptyActivity();
  const list = $('#activityList');
  if (S.gateEl && S.gateEl.parentNode === list) {
    S.gateEl.querySelector('.ev-text').textContent = text || 'Checking the next step…';
    scrollActivity();
    return;
  }
  S.gateEl = appendEvent('thinking', 'spark', text || 'Checking the next step…');
}

function addUserTrace(text) {
  S.gateEl && (S.gateEl.remove(), S.gateEl = null);
  clearEmptyActivity();
  const list = $('#activityList');
  const ev = h('div', { class: 'ev user' });
  ev.append(h('div', { class: 'ev-ico' }, icon('user')));
  const body = h('div', { class: 'ev-body' });
  const draftEl = S.lastLiveEls.user;
  if (draftEl && draftEl.classList.contains('live-draft')) {
    draftEl.querySelector('.ev-text').textContent = text;
    draftEl.classList.remove('live-draft');
    S.lastLiveEls.user = null;
    return;
  }
  body.append(h('div', { class: 'ev-text', text }));
  ev.append(body);
  list.append(ev);
  pruneActivity();
  scrollActivity();
}

function addAgentTrace(text, spoken) {
  if (!text) return;
  // Skip an immediate duplicate.
  const list = $('#activityList');
  const last = list.querySelector('.ev.agent:last-child .ev-text');
  if (last && last.textContent === text && !S.lastLiveEls.agent) return;
  S.gateEl && (S.gateEl.remove(), S.gateEl = null);
  if (S.lastLiveEls.agent && S.lastLiveEls.agent.classList.contains('live-draft')) {
    S.lastLiveEls.agent.querySelector('.ev-text').textContent = text;
    S.lastLiveEls.agent.classList.remove('live-draft');
    S.lastLiveEls.agent = null;
  } else {
    clearEmptyActivity();
    const ev = h('div', { class: 'ev agent' });
    ev.append(h('div', { class: 'ev-ico' }, icon('bot')));
    const body = h('div', { class: 'ev-body' });
    body.append(h('div', { class: 'ev-text', text }));
    ev.append(body);
    list.append(ev);
    pruneActivity();
    scrollActivity();
  }
  if (spoken) speak(text);
}

function addCommandTrace(data) {
  clearEmptyActivity();
  const list = $('#activityList');
  const ev = h('div', { class: 'ev cmd' });
  ev.append(h('div', { class: 'ev-ico' }, icon('cmd')));
  const body = h('div', { class: 'ev-body' });
  body.append(h('div', { class: 'ev-text', text: data.text || '' }));
  const mode = data.mode || '';
  const meta = h('div', { class: 'ev-meta' }, h('span', { class: 'chip' + (mode === 'drive' ? ' err' : ' teal'), text: mode === 'drive' ? 'drive' : mode === 'guide' ? 'guide' : 'dry run' }));
  body.append(meta);
  ev.append(body);
  list.append(ev);
  pruneActivity();
  scrollActivity();
}

function addStopTrace(text) {
  S.gateEl && (S.gateEl.remove(), S.gateEl = null);
  clearEmptyActivity();
  const list = $('#activityList');
  const ev = h('div', { class: 'ev stop' });
  ev.append(h('div', { class: 'ev-ico' }, icon('stop')));
  ev.append(h('div', { class: 'ev-body' }, h('div', { class: 'ev-text', text })));
  list.append(ev);
  pruneActivity();
  scrollActivity();
}

function appendLiveTranscript(role, text, final) {
  clearEmptyActivity();
  const list = $('#activityList');
  let el = S.lastLiveEls[role];
  if (!el || !el.isConnected) {
    el = h('div', { class: 'ev ' + (role === 'user' ? 'user' : 'agent') + ' live-draft' });
    el.append(h('div', { class: 'ev-ico' }, icon(role === 'user' ? 'user' : 'bot')));
    const body = h('div', { class: 'ev-body' });
    body.append(h('div', { class: 'ev-text', text }));
    body.append(h('div', { class: 'ev-meta' }, h('span', { class: 'chip teal', text: role === 'user' ? 'you · live' : 'Opendive · live' })));
    el.append(body);
    list.append(el);
    pruneActivity();
    S.lastLiveEls[role] = el;
  } else {
    el.querySelector('.ev-text').textContent = text;
  }
  if (final) { el.classList.remove('live-draft'); if (S.lastLiveEls[role] === el) S.lastLiveEls[role] = null; }
  scrollActivity();
}

// -------------------------------------------------------------------- tasks
function renderTasks() {
  const tasks = (S.snap && S.snap.tasks) || [];
  const list = $('#taskList');
  $('#taskCount').textContent = tasks.length ? `${tasks.length}` : '0';
  list.replaceChildren();
  if (!tasks.length) { list.append(h('div', { class: 'task-empty', text: 'No tasks yet.' })); return; }
  for (const t of tasks) {
    const state = String(t.state || '');
    const chipCls = state === 'active' ? 'chip accent' : state === 'done' ? 'chip ok' : state === 'stopped' ? 'chip warn' : 'chip';
    const note = (t.notes && t.notes.length) ? t.notes[t.notes.length - 1] : '';
    const row = h('div', { class: 'task-row' });
    const main = h('div', { class: 'task-main' },
      h('div', { class: 'task-title', text: t.title || 'Task', title: t.title || '' }),
      note ? h('div', { class: 'task-note', text: note, title: note }) : null);
    row.append(main);
    row.append(h('span', { class: chipCls, text: state === 'active' ? 'running' : state || 'task' }));
    const actions = h('div', { class: 'task-actions' });
    if (state !== 'active') {
      actions.append(h('button', { class: 'icon-btn', title: 'Activate this task', onclick: () => taskAction('activate', t.task_id), html: '<svg><use href="#i-play"/></svg>' }));
    }
    actions.append(h('button', { class: 'icon-btn', title: 'Dismiss', onclick: () => taskAction('dismiss', t.task_id), html: '<svg><use href="#i-close-task"/></svg>' }));
    row.append(actions);
    list.append(row);
  }
}

async function taskAction(op, task_id) {
  if (!send({ type: 'task_action', op, task_id })) {
    try { await apiPost('/api/task_action', { op, task_id }); } catch (e) { toast('error', e.message); }
  }
}

// ------------------------------------------------------------- confirmation
function showConfirm(data) {
  S.confirm = { id: data.confirm_id, summary: data.summary || '', total: Math.max(1, Number(data.countdown_s) || 30), deadline: Date.now() + Math.max(1, Number(data.countdown_s) || 30) * 1000 };
  $('#confirmSummary').textContent = S.confirm.summary;
  $('#confirmLayer').classList.add('on');
  clearInterval(S.confirmTimer);
  const tick = () => {
    if (!S.confirm) return;
    const left = Math.max(0, S.confirm.deadline - Date.now());
    $('#confirmTimer').style.width = Math.max(0, Math.min(100, (left / (S.confirm.total * 1000)) * 100)) + '%';
    if (left <= 0) clearInterval(S.confirmTimer);
  };
  tick();
  S.confirmTimer = setInterval(tick, 200);
  try { $('#confirmApprove').focus({ preventScroll: true }); } catch (e) {}
}
function answerConfirm(approved) {
  if (!S.confirm) return;
  const id = S.confirm.id;
  clearInterval(S.confirmTimer);
  S.confirm = null;
  $('#confirmLayer').classList.remove('on');
  if (!send({ type: 'confirm', confirm_id: id, approved })) {
    apiPost('/api/confirm', { confirm_id: id, approved }).catch(e => toast('error', e.message));
  }
  toast(approved ? 'ok' : 'warn', approved ? 'Approved' : 'Denied', { timeout: 2200 });
}

// -------------------------------------------------------------- audio: voice
let playCtx = null, playNext = 0;
const playSources = new Set();
function ensurePlayCtx() {
  if (!playCtx) { const Ctx = window.AudioContext || window.webkitAudioContext; playCtx = new Ctx(); }
  return playCtx;
}
function stopPlayback() {
  // Interrupt the agent's voice now: drop every queued chunk and stop the current one.
  for (const src of playSources) { try { src.stop(); } catch (e) {} }
  playSources.clear();
  playNext = 0;
  try { if ('speechSynthesis' in window) speechSynthesis.cancel(); } catch (e) {}
}
function playPCM(buf) {
  try {
    const i16 = new Int16Array(buf);
    if (!i16.length) return;
    const ctx = ensurePlayCtx();
    if (ctx.state === 'suspended') ctx.resume().catch(() => {});
    const f32 = new Float32Array(i16.length);
    for (let i = 0; i < i16.length; i++) f32[i] = i16[i] / 32768;
    const ab = ctx.createBuffer(1, f32.length, 24000);
    ab.copyToChannel(f32, 0);
    const src = ctx.createBufferSource();
    src.buffer = ab; src.connect(ctx.destination);
    playSources.add(src);
    src.onended = () => playSources.delete(src);
    const now = ctx.currentTime;
    if (playNext < now + 0.04) playNext = now + 0.04;
    src.start(playNext);
    playNext += ab.duration;
  } catch (e) { /* ignore audio errors */ }
}

function encodePCM(f32, inRate, outRate) {
  const ratio = inRate / outRate;
  const n = Math.max(1, Math.floor(f32.length / ratio));
  const out = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const pos = i * ratio, i0 = Math.floor(pos), i1 = Math.min(f32.length - 1, i0 + 1), w = pos - i0;
    let s = f32[i0] * (1 - w) + f32[i1] * w;
    s = Math.max(-1, Math.min(1, s));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return out.buffer;
}

function keyEnvFor(vendor) {
  const map = { groq: 'GROQ_API_KEY', dashscope: 'DASHSCOPE_API_KEY' };
  if (map[vendor]) return map[vendor];
  const p = S.providers.find(x => x.id === vendor);
  return p && p.key_env ? p.key_env : null;
}

async function startMic(mode) {
  if (mode === 'ptt' && (!S.settings.stt || S.settings.stt === 'off')) {
    toast('warn', 'Speech-to-text is off. Turn it on in Settings → Voice & Speech.', { action: { label: 'Open', run: () => openSettings('voice') } });
    return false;
  }
  if (S.mic.mode === mode) return true;
  detachMic();
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    const msg = 'Microphone access is not available in this window.';
    toast('error', msg);
    if (mode === 'live') micFailed(msg);
    return false;
  }
  try {
    let stream = S.mic.stream;
    if (!stream || !stream.active) {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      S.mic.stream = stream;
    }
    // A real device failure (unplugged, disabled): report it honestly and close Live.
    stream.getAudioTracks().forEach(t => {
      t.onended = () => {
        if (S.mic.mode === 'live') { detachMic(); releaseMic(); micFailed('Microphone disconnected'); }
      };
    });
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!S.mic.ctx) S.mic.ctx = new Ctx();
    await S.mic.ctx.resume().catch(() => {});
    const source = S.mic.ctx.createMediaStreamSource(stream);
    const node = S.mic.ctx.createScriptProcessor(2048, 1, 1);
    const inRate = S.mic.ctx.sampleRate;
    node.onaudioprocess = (e) => {
      if (S.mic.mode !== mode) return;
      const ch = e.inputBuffer.getChannelData(0);
      const pcm = encodePCM(ch, inRate, 24000);
      if (S.ws && S.ws.readyState === 1) S.ws.send(pcm);
    };
    source.connect(node);
    node.connect(S.mic.ctx.destination);
    S.mic.source = source; S.mic.node = node; S.mic.mode = mode;
    return true;
  } catch (err) {
    const msg = 'Microphone unavailable: ' + (err && err.message ? err.message : err);
    toast('error', msg);
    if (mode === 'live') micFailed(msg);
    return false;
  }
}
function micFailed(msg) {
  // A real microphone failure (permission denied, device unplugged): show ERROR honestly.
  S.micState = { state: 'ERROR', live: false, wanted: false, error: msg, detail: msg };
  S.liveStarting = false;
  send({ type: 'mic_error', message: msg });
  updateLiveUI();
}
function detachMic() {
  try { if (S.mic.node) { S.mic.node.onaudioprocess = null; S.mic.node.disconnect(); } } catch (e) {}
  try { if (S.mic.source) S.mic.source.disconnect(); } catch (e) {}
  S.mic.node = null; S.mic.source = null; S.mic.mode = null;
}
function releaseMic() {
  detachMic();
  try { if (S.mic.stream) S.mic.stream.getTracks().forEach(t => t.stop()); } catch (e) {}
  S.mic.stream = null;
  try { if (S.mic.ctx) S.mic.ctx.close(); } catch (e) {}
  S.mic.ctx = null;
}

async function pttStart() {
  if (S.ptt || S.mic.mode === 'live') return;
  if (!S.wsOpen) { toast('error', 'Not connected to Opendive yet.'); return; }
  if (!(await startMic('ptt'))) return;
  S.ptt = true;
  send({ type: 'ptt', active: true });
  renderMicUI();
}
function pttStop() {
  if (!S.ptt) return;
  S.ptt = false;
  detachMic();
  send({ type: 'ptt', active: false });
  renderMicUI();
}

function renderMicUI() {
  for (const [btnId, labelId] of [['#micBtn', '#micLabel'], ['#chatMicBtn', '#chatMicLabel']]) {
    const btn = $(btnId), label = $(labelId);
    if (!btn || !label) continue;
    if (S.mic.mode === 'live') {
      btn.disabled = true; btn.classList.remove('recording'); label.textContent = 'Live';
    } else {
      btn.disabled = false;
      btn.classList.toggle('recording', S.ptt);
      label.textContent = S.ptt ? 'Release to send' : 'Hold to talk';
    }
  }
}

const MIC_LABELS = {
  OFF: 'Mic off', CONNECTING: 'Connecting…', LISTENING: 'Listening', SPEECH_DETECTED: 'Hearing you…',
  TRANSCRIBING: 'Transcribing…', THINKING: 'Thinking…', EXECUTING: 'Working…', SPEAKING: 'Speaking…',
  INTERRUPTED: 'Interrupted — listening', ERROR: 'Mic error', RECONNECTING: 'Reconnecting…',
};
function renderMicState() {
  const ms = S.micState || { state: 'OFF' };
  const label = MIC_LABELS[ms.state] || ms.state || 'Mic off';
  for (const id of ['#micState', '#chatMicState']) {
    const el = $(id);
    if (!el) continue;
    el.textContent = ms.state === 'ERROR' && ms.error ? 'Mic error: ' + ms.error : label;
    el.className = 'chip' + (ms.state === 'ERROR' ? ' err' : (ms.wanted || ms.live ? ' teal' : ''));
    el.title = ms.error || 'Live Voice Mode microphone state';
  }
  const bar = $('#liveBarText');
  if (bar && (ms.wanted || ms.live)) bar.textContent = label;
}

function updateLiveUI() {
  const live = (S.snap && S.snap.live) || {};
  const on = !!live.on || S.liveStarting || !!(S.micState && S.micState.wanted);
  for (const [btnId, labelId] of [['#liveBtn', '#liveLabel'], ['#chatLiveBtn', '#chatLiveLabel']]) {
    const btn = $(btnId), label = $(labelId);
    if (!btn || !label) continue;
    if (on) {
      btn.classList.remove('soft-accent'); btn.classList.add('stop-live');
      label.textContent = 'End Live';
    } else {
      btn.classList.add('soft-accent'); btn.classList.remove('stop-live');
      label.textContent = 'Go Live';
    }
  }
  const chip = $('#liveChip');
  if (live.on) chip.replaceChildren(h('span', { class: 'chip accent' }, 'Live · ' + String(live.provider || '').split(':')[0]));
  else if (S.liveStarting) chip.replaceChildren(h('span', { class: 'chip accent' }, 'Starting Live…'));
  else chip.replaceChildren();
  const bar = $('#liveBar');
  if (live.on || S.liveStarting || (S.micState && S.micState.wanted)) bar.classList.add('on'); else bar.classList.remove('on');
  renderMicUI();
  renderMicState();
}

async function toggleLive() {
  const live = (S.snap && S.snap.live) || {};
  const wanted = !!(S.micState && S.micState.wanted);
  if (live.on || S.liveStarting || wanted) {
    // The user's explicit OFF: release the microphone and end the live session.
    S.liveStarting = false;
    send({ type: 'live', on: false });
    detachMic(); releaseMic();
    stopPlayback();
    S.micState = { state: 'OFF', live: false, wanted: false, error: null, detail: '' };
    if (S.snap) S.snap.live = { on: false, provider: null, fps: null, error: null };
    updateLiveUI();
    return;
  }
  const spec = S.settings.live_provider || '';
  const vendor = spec.split(':')[0].replace('-live', '').replace('-realtime', '');
  const env = keyEnvFor(vendor === 'gemini' ? 'gemini' : vendor === 'openai' ? 'openai' : vendor);
  if (env && !S.keysSaved.includes(env)) {
    toast('warn', `Live voice needs ${env} saved in AI Providers.`, { action: { label: 'Open', run: () => openSettings('providers') } });
    return;
  }
  if (!S.wsOpen) { toast('error', 'Not connected to Opendive yet.'); return; }
  if (!(await startMic('live'))) return;
  S.liveStarting = true;
  send({ type: 'live', on: true });
  updateLiveUI();
  setTimeout(() => { if (S.liveStarting && !(S.snap && S.snap.live && S.snap.live.on)) { S.liveStarting = false; updateLiveUI(); } }, 8000);
}

// --------------------------------------------------------------- text to speech
function loadVoices() {
  if (!('speechSynthesis' in window)) return;
  S.voices = speechSynthesis.getVoices() || [];
}
function speak(text) {
  if (!S.settings.voice_replies || !('speechSynthesis' in window) || !text) return;
  const live = (S.snap && S.snap.live && S.snap.live.on) || S.mic.mode;
  if (live) return;
  try {
    const u = new SpeechSynthesisUtterance(text);
    const v = (speechSynthesis.getVoices() || []).find(x => x.name === S.settings.voice_name);
    if (v) u.voice = v;
    u.rate = Math.max(0.25, Math.min(3, Number(S.settings.voice_rate) || 1));
    speechSynthesis.speak(u);
  } catch (e) { /* ignore */ }
}
function testVoice() {
  if (!('speechSynthesis' in window)) { toast('warn', 'This Windows install has no speech voices.'); return; }
  loadVoices();
  const u = new SpeechSynthesisUtterance('Hi, I am Opendive. I can see your screen, move the pointer and explain each step.');
  const v = (speechSynthesis.getVoices() || []).find(x => x.name === S.settings.voice_name);
  if (v) u.voice = v;
  u.rate = Math.max(0.25, Math.min(3, Number(S.settings.voice_rate) || 1));
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
}

// ----------------------------------------------------------------- websocket
function connectWS() {
  if (!TOKEN) { toast('error', 'Missing launch token. Start Opendive from the app.'); return; }
  const proto = location.protocol === 'https:' ? 'wss://' : 'ws://';
  const ws = new WebSocket(proto + location.host + '/ws?token=' + encodeURIComponent(TOKEN));
  ws.binaryType = 'arraybuffer';
  S.ws = ws;
  ws.onopen = () => { S.wsOpen = true; send({ type: 'refresh' }); updateConn(); };
  ws.onmessage = (ev) => {
    if (typeof ev.data === 'string') {
      let msg; try { msg = JSON.parse(ev.data); } catch (e) { return; }
      handleEvent(msg);
    } else if (ev.data instanceof ArrayBuffer) {
      playPCM(ev.data);
    }
  };
  ws.onclose = () => {
    if (S.ws === ws) S.wsOpen = false;
    updateConn();
    setTimeout(() => { if (S.ws === ws) connectWS(); }, 1200);
  };
  ws.onerror = () => { try { ws.close(); } catch (e) {} };
}

function handleEvent(msg) {
  const type = msg.type, d = msg.data || {};
  switch (type) {
    case 'snapshot': applySnapshot(d); break;
    case 'connection':
      if (d.status === 'starting') { if (S.snap) { S.snap.connected = false; S.snap.status = 'starting'; } updateConn(); updateStateLine(); }
      if (d.status === 'connected') { S.conn = d; refreshState(); }
      if (d.status === 'error') {
        if (S.snap) { S.snap.connected = false; S.snap.status = 'error'; S.snap.error = d.error || 'Connection error'; }
        updateConn();
        toast('error', d.error || 'The Opendive brain stopped.');
      }
      break;
    case 'label':
      if (S.snap) S.snap.label = d.label || 'Idle';
      if (['Listening', 'Idle', 'Paused', 'Stopped'].includes(d.label) && S.gateEl) { S.gateEl.remove(); S.gateEl = null; }
      updateStateLine();
      break;
    case 'activity': {
      const kind = d.kind || '';
      if (kind === 'gate') addThinking(d.text || 'Checking the next step…');
      else if (kind === 'command') addCommandTrace(d);
      else if (kind === 'stop') addStopTrace(d.text || 'Stopped');
      else addThinking(d.text || '');
      break;
    }
    case 'tasks':
      if (S.snap) S.snap.tasks = d.tasks || [];
      renderTasks();
      break;
    case 'say':
      addAgentTrace(d.text || '', true);
      break;
    case 'transcript':
      appendLiveTranscript(d.role === 'user' ? 'user' : 'agent', d.text || '', !!d.final);
      break;
    case 'live_activity': {
      const bar = $('#liveBarText'), lb = $('#liveBar');
      if (d.interrupted) { stopPlayback(); bar.textContent = 'Interrupted — listening'; lb.className = 'livebar on'; }
      else if (d.active) {
        const agent = d.who !== 'user' && d.who !== 'you';
        bar.textContent = agent ? 'Opendive is speaking…' : 'Opendive hears you…';
        lb.className = 'livebar on' + (agent ? ' agent' : '');
      } else { bar.textContent = 'Live session active'; lb.className = 'livebar on'; }
      break;
    }
    case 'live':
      if (S.snap) S.snap.live = { on: !!d.on, provider: d.provider || null, fps: d.fps || null, error: d.error || null };
      S.liveStarting = false;
      // The microphone stays open while Live is wanted: the engine reconnects a
      // closed session and sends a 'mic' state. Only OFF or ERROR closes the mic.
      updateLiveUI();
      break;
    case 'mic':
      S.micState = { state: d.state || 'OFF', live: !!d.live, wanted: !!d.wanted, error: d.error || null, detail: d.detail || '' };
      if (d.state === 'OFF' || d.state === 'ERROR') {
        if (S.mic.mode === 'live') { detachMic(); releaseMic(); }
      }
      if (d.state === 'ERROR' && d.error) toast('error', 'Live voice stopped: ' + d.error);
      updateLiveUI();
      break;
    case 'stop':
      stopPlayback();
      break;
    case 'workflow_draft':
      if (d.draft) {
        S.chatDraft = d.draft;
        renderChat();
        toast('info', 'Workflow draft ready. Confirm it in Chat.', { action: { label: 'Open Chat', run: () => switchView('chat') } });
      }
      break;
    case 'providers':
      if (S.snap) S.snap.provider_library = { library: d.library, routing: d.routing, active: d.active };
      if (S.view === 'settings') renderSettings();
      break;
    case 'confirm':
      showConfirm(d);
      break;
    case 'confirm_closed':
      if (S.confirm && S.confirm.id === d.confirm_id) { clearInterval(S.confirmTimer); S.confirm = null; $('#confirmLayer').classList.remove('on'); }
      break;
    case 'attention':
      // The app flashes in the taskbar; focus stays on the app being controlled.
      break;
    case 'error':
      if (d.code === 'connection') { if (S.snap) { S.snap.connected = false; S.snap.status = 'error'; S.snap.error = d.message; } updateConn(); }
      else if (S.snap) S.snap.error = d.message;
      toast('error', d.message || 'Something went wrong.');
      break;
    case 'needs_settings':
      toast('warn', 'Opendive needs a setting before it can continue' + (d.code ? ': ' + d.code : ''), { action: { label: 'Open settings', run: () => openSettings('providers') } });
      break;
    case 'capture_note':
      if (S.snap) S.snap.capture_note = d.note || null;
      updateCaptureMeta(d.note);
      break;
    case 'preview':
      showPreview(d.jpeg);
      break;
    case 'brain.log':
      if (S.snap) { S.snap.brain_log = S.snap.brain_log || []; S.snap.brain_log.push(d.line); if (S.snap.brain_log.length > 80) S.snap.brain_log.shift(); }
      updateBrainLog();
      break;
    case 'state':
      if (S.snap) {
        for (const k of ['status', 'connected', 'label', 'error', 'session', 'brain', 'port', 'tasks', 'live', 'mic', 'queue', 'capture_note']) {
          if (k in d) S.snap[k] = d[k];
        }
        if (d.mic) S.micState = { state: d.mic.state || 'OFF', live: !!d.mic.live, wanted: !!d.mic.wanted, error: d.mic.error || null, detail: d.mic.detail || '' };
      }
      updateConn(); updateStateLine(); renderTasks(); updateLiveUI();
      break;
    case 'settings':
      S.settings = d.settings || S.settings;
      if (S.snap) S.snap.settings = S.settings;
      updateTopbar(); renderModeUI();
      if (S.view === 'settings' && !isEditingSettings()) renderSettings();
      break;
    case 'test':
      if (d.vendor) { S.tested[d.vendor] = d.result; if (S.view === 'settings') renderSettings(); }
      break;
    case 'hotkeys':
      S.hotkeyNotes = d.notes || [];
      if (S.snap) S.snap.hotkey_notes = S.hotkeyNotes;
      if (S.view === 'settings' && S.tab === 'shortcuts') renderSettings();
      break;
    case 'hotkey':
      if (d.name === 'talk') { if (S.ptt) pttStop(); else pttStart(); }
      break;
    case 'chat':
      if (d.cleared) { S.chat = []; S.chatDraft = null; renderChat(); break; }
      if (d.message) {
        S.chat = S.chat || [];
        if (!S.chat.some(m => m.id === d.message.id)) S.chat.push(d.message);
        if (S.chat.length > 300) S.chat = S.chat.slice(-300);
        S._chatForceScroll = true;
        renderChat();
      }
      break;
    case 'workflows':
      S.workflows = d.workflows || [];
      renderWorkflows();
      break;
    case 'workflow_runs': {
      const wid = d.workflow_id;
      const runs = (S.workflowRuns || []).filter(r => r.workflow_id !== wid).concat(d.runs || []);
      runs.sort((a, b) => b.id - a.id);
      S.workflowRuns = runs.slice(0, 60);
      renderWorkflowRuns();
      break;
    }
    case 'mcp':
      S.mcp = d.mcp || S.mcp;
      renderMcp();
      break;
  }
}

function isEditingSettings() {
  const a = document.activeElement;
  return !!(a && a.closest && a.closest('#settingsContent') && ['INPUT', 'TEXTAREA', 'SELECT'].includes(a.tagName));
}

// ---------------------------------------------------------------- preview UI
function showPreview(b64) {
  if (!b64) return;
  const img = $('#previewImg');
  img.src = 'data:image/jpeg;base64,' + b64;
  img.classList.add('on');
  const empty = $('#screenEmpty'); if (empty) empty.style.display = 'none';
  const live = $('#screenLive'); live.classList.add('on');
  clearTimeout(showPreview._t);
  showPreview._t = setTimeout(() => { live.classList.remove('on'); }, 2500);
  const meta = $('#captureMeta');
  meta.textContent = `${S.settings.max_edge}px · ${S.settings.fps} fps`;
}
function updateCaptureMeta(note) {
  const meta = $('#captureMeta');
  if (note) { meta.textContent = String(note).slice(0, 90); return; }
  if ($('#previewImg').classList.contains('on')) meta.textContent = `${S.settings.max_edge}px · ${S.settings.fps} fps`;
  else meta.textContent = 'waiting for a frame';
}
function updateBrainLog() {
  const pre = $('#brainLogPre');
  if (pre && S.snap) { pre.textContent = (S.snap.brain_log || []).join('\n'); pre.scrollTop = pre.scrollHeight; }
}

// -------------------------------------------------------------------- prompt
async function submitPrompt() {
  const input = $('#promptInput');
  const text = input.value.trim();
  if (!text) return;
  if (!S.snap || !S.snap.connected) {
    if (!S.wsOpen) { toast('error', 'Opendive is not connected yet. Wait for the status to turn green.'); return; }
  }
  const ok = send({ type: 'text', text });
  if (!ok) { toast('error', 'Not connected to Opendive yet.'); return; }
  input.value = ''; autoGrow(input);
  addUserTrace(text);
}

function autoGrow(el) {
  el.style.height = 'auto';
  el.style.height = Math.min(120, el.scrollHeight) + 'px';
}

// ------------------------------------------------------------------ settings
const TABS = [
  { id: 'general', name: 'General', icon: 'sliders' },
  { id: 'providers', name: 'AI Providers', icon: 'key' },
  { id: 'models', name: 'Models', icon: 'cpu' },
  { id: 'voice', name: 'Voice & Speech', icon: 'volume' },
  { id: 'control', name: 'Computer Control', icon: 'pointer' },
  { id: 'capture', name: 'Screen Capture', icon: 'monitor' },
  { id: 'safety', name: 'Safety & Permissions', icon: 'shield' },
  { id: 'shortcuts', name: 'Keyboard Shortcuts', icon: 'kbd' },
  { id: 'advanced', name: 'Advanced', icon: 'cpu' },
  { id: 'about', name: 'About', icon: 'info' },
];

function switchView(view) {
  S.view = view;
  $$('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + view));
  $$('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.view === view));
  if (view === 'settings') renderSettings();
  if (view === 'chat') { S._chatForceScroll = true; renderChat(); }
  if (view === 'workflows') renderWorkflows();
  if (view === 'mcp') renderMcp();
}
function openSettings(tab) {
  if (tab) S.tab = tab;
  switchView('settings');
}
function switchSettingsTab(tab) {
  S.tab = tab;
  if (S.view !== 'settings') { switchView('settings'); return; }
  renderSettings();
  $('#settingsContent').scrollTop = 0;
}

function renderSettingsNav() {
  const nav = $('#settingsNav');
  nav.replaceChildren();
  for (const t of TABS) {
    nav.append(h('button', { class: S.tab === t.id ? 'active' : '', onclick: () => switchSettingsTab(t.id) }, icon(t.icon), t.name));
  }
}

function group(title, ...rows) {
  const g = h('div', { class: 'set-group' });
  if (title) g.append(h('div', { class: 'set-group-title', text: title }));
  for (const r of rows.flat()) if (r) g.append(r);
  return g;
}
function setRow(title, desc, control, opts = {}) {
  const label = h('div', { class: 'set-label' }, title ? h('b', { text: title }) : null, desc ? h('span', { text: desc }) : null);
  if (opts.stack) {
    return h('div', { class: 'set-row stack' }, h('div', { class: 'set-row-top' }, label), h('div', { class: 'set-control wrap', style: { flex: 'none' } }, control));
  }
  return h('div', { class: 'set-row' }, label, h('div', { class: 'set-control' + (opts.wrap ? ' wrap' : '') }, control));
}
function toggleEl(key, onchange) {
  const input = h('input', { type: 'checkbox', checked: !!S.settings[key], onchange: async (e) => {
    if (onchange) { const keep = await onchange(e.target.checked, e.target); if (keep === false) { e.target.checked = !e.target.checked; return; } return; }
    try { await saveSettings({ [key]: e.target.checked }); } catch (err) { e.target.checked = !e.target.checked; }
  } });
  return h('label', { class: 'toggle' }, input, h('span'));
}
function toggleRow(title, desc, key, onchange) {
  return setRow(title, desc, toggleEl(key, onchange));
}
function selectEl(key, options, after, opts = {}) {
  const sel = h('select', { class: 'select' + (opts.full ? ' full' : '') });
  for (const o of options) sel.append(h('option', { value: o.value, selected: String(S.settings[key]) === String(o.value), text: o.label, disabled: !!o.disabled }));
  sel.addEventListener('change', async () => {
    const raw = sel.value;
    const val = opts.number ? Number(raw) : raw;
    try { const r = await saveSettings({ [key]: val }); if (after) after(val, r); } catch (err) { sel.value = String(S.settings[key]); }
  });
  return sel;
}
function selectRow(title, desc, key, options, opts = {}) {
  return setRow(title, desc, selectEl(key, options, opts.after, opts));
}
function rangeRow(title, desc, key, opts) {
  const fmt = opts.format || (v => String(v));
  const valSpan = h('span', { class: 'range-val', text: fmt(S.settings[key]) });
  const input = h('input', { type: 'range', min: opts.min, max: opts.max, step: opts.step, value: S.settings[key] });
  input.addEventListener('input', () => { valSpan.textContent = fmt(Number(input.value)); });
  input.addEventListener('change', async () => {
    const val = opts.int ? parseInt(input.value, 10) : parseFloat(input.value);
    try { await saveSettings({ [key]: val }); valSpan.textContent = fmt(val); } catch (err) { input.value = S.settings[key]; valSpan.textContent = fmt(S.settings[key]); }
  });
  return setRow(title, desc, [input, valSpan]);
}
function textRow(title, desc, key, opts = {}) {
  const input = h('input', { class: 'input ' + (opts.cls || 'short'), type: opts.type || 'text', value: S.settings[key] == null ? '' : String(S.settings[key]), placeholder: opts.placeholder || '', min: opts.min, max: opts.max });
  input.addEventListener('change', async () => {
    let val = input.value.trim();
    if (opts.number) {
      val = val === '' ? opts.allowEmpty ? 0 : opts.fallback : Number(val);
      if (!Number.isFinite(val)) { toastsBadNumber(); input.value = String(S.settings[key]); return; }
    }
    if (val === S.settings[key]) return;
    try { await saveSettings({ [key]: val }); } catch (err) { input.value = String(S.settings[key]); }
  });
  return setRow(title, desc, input, { wrap: true });
}
function toastsBadNumber() { toast('error', 'Enter a number.'); }

function noteBox(text, kind, iconName) {
  return h('div', { class: 'note-box ' + (kind || '') }, icon(iconName || 'info'), h('div', { text }));
}

function renderSettings() {
  renderSettingsNav();
  const host = $('#settingsContent');
  if (!S.snap) { host.replaceChildren(h('div', { class: 'set-intro', text: 'Connecting to Opendive…' })); return; }
  const tab = TABS.find(t => t.id === S.tab) || TABS[0];
  const render = RENDERERS[tab.id] || (() => h('div'));
  let node;
  try { node = render(); } catch (err) { node = noteBox('Could not draw this page: ' + (err && err.message ? err.message : err), 'err', 'alert'); }
  host.replaceChildren(node);
  if (tab.id === 'advanced') { const pre = $('#brainLogPre'); if (pre) pre.scrollTop = pre.scrollHeight; }
}

function openUrl(url) {
  apiPost('/api/open-url', { url }).catch(e => toast('error', e.message));
}

// -------------------------------------------------------- shared key controls
function keyControls(account, opts = {}) {
  const saved = S.keysSaved.includes(account);
  const draft = S.drafts.keys[account] || '';
  const input = h('input', { class: 'input mono', type: 'password', placeholder: saved ? 'Saved — type a new key to replace it' : (opts.placeholder || 'Paste API key'), value: draft, autocomplete: 'off', spellcheck: 'false' });
  const saveBtn = h('button', { class: 'btn sm', disabled: !draft.trim(), text: saved ? 'Update key' : 'Save key' });
  input.addEventListener('input', () => { S.drafts.keys[account] = input.value; saveBtn.disabled = !input.value.trim(); });
  saveBtn.addEventListener('click', async () => {
    const value = (S.drafts.keys[account] || '').trim();
    if (!value) return;
    saveBtn.disabled = true; saveBtn.textContent = 'Saving…';
    try {
      const r = await apiPost('/api/keys', { account, value });
      S.drafts.keys[account] = '';
      S.keysSaved = r.keys_saved || S.keysSaved;
      if (r.settings) { S.settings = r.settings; if (S.snap) S.snap.settings = r.settings; }
      updateTopbar(); renderModeUI(); markSaved('Key saved');
      toast('ok', 'Key saved securely for ' + (opts.name || account) + '. Opendive is restarting its brain.');
      if (opts.onChanged) opts.onChanged();
      if (S.view === 'settings') renderSettings();
    } catch (err) { toast('error', err.message); saveBtn.disabled = false; saveBtn.textContent = saved ? 'Update key' : 'Save key'; }
  });
  const removeBtn = saved ? h('button', { class: 'btn sm ghost', title: 'Remove the saved key', text: 'Remove' }) : null;
  if (removeBtn) removeBtn.addEventListener('click', async () => {
    removeBtn.disabled = true;
    try {
      const r = await apiPost('/api/keys/delete', { account });
      S.keysSaved = r.keys_saved || [];
      delete S.tested[opts.testVendor || account];
      toast('ok', (opts.name || account) + ' key removed.');
      if (opts.onChanged) opts.onChanged();
      if (S.view === 'settings') renderSettings();
    } catch (err) { toast('error', err.message); removeBtn.disabled = false; }
  });
  const row = h('div', { class: 'prov-row' }, input, saveBtn, removeBtn);
  return { row };
}

// ---------------------------------------------------------- settings: General
function renderGeneral() {
  const modes = [
    { value: 'dry-run', label: 'Dry run — plan every step, touch nothing' },
    { value: 'guide', label: 'Guide — watch and explain, touch nothing' },
    { value: 'drive', label: 'Drive — real mouse and keyboard control' },
  ];
  const modeSel = h('select', { class: 'select' });
  for (const m of modes) modeSel.append(h('option', { value: m.value, selected: S.settings.mode === m.value, text: m.label }));
  modeSel.addEventListener('change', async () => {
    const want = modeSel.value;
    if (want === S.settings.mode) return;
    modeSel.value = S.settings.mode;
    await setMode(want);
  });

  return h('div', { class: 'set-section' },
    h('p', { class: 'set-intro', text: 'How Opendive looks and behaves on this PC. Provider, model and voice settings have their own pages.' }),
    group('Control mode',
      setRow('How Opendive acts', 'Dry run and Guide never touch your apps. Drive controls the real pointer and keyboard after you allow it.', modeSel),
      setRow('Preview the floating overlay', 'Shows the cursor ring, caption bubbles and drawing shapes on your screen for a few seconds.', h('button', { class: 'btn sm', onclick: () => apiPost('/api/preview').catch(e => toast('error', e.message)) }, icon('eye'), 'Preview overlay')),
    ),
    group('Floating overlay',
      toggleRow('Show the floating overlay', 'Cursor ring, captions near the pointer, and on-screen drawings.', 'overlay'),
      toggleRow('Caption bubbles', 'Show short captions near the cursor for your speech and Opendive\'s explanations.', 'captions'),
      toggleRow('Follow the cursor', 'Keep captions next to the real cursor. Turn off to pin them in place.', 'follow_cursor'),
      toggleRow('Draw on screen', 'Let Opendive highlight, circle, point and label things on your screen.', 'drawing'),
      selectRow('Cursor speed', 'How the pointer glides to each target in Drive mode.', 'cursor_speed', [
        { value: 'slow', label: 'Slow and careful' }, { value: 'normal', label: 'Normal' }, { value: 'fast', label: 'Fast' },
      ]),
      rangeRow('Overlay strength', 'How strong the cursor ring, click pulses and captions look. Indigo means Opendive is acting; teal means you clicked.', 'overlay_intensity', { min: 0.3, max: 1.0, step: 0.05, format: v => Math.round(Number(v) * 100) + '%' }),
    ),
    group('Dynamic Island',
      toggleRow('Show the Dynamic Island', 'A small pill at the top of the screen with the live state and Talk, Stop and Open buttons.', 'island'),
      toggleRow('Minimize to the Island', 'When you switch to another app, Opendive minimizes its window and stays reachable from the Island.', 'island_auto_minimize'),
    ),
    group('Shortcut reminder',
      setRow('Talk to Opendive', 'Hold the mic button, or press this shortcut anywhere to start and stop voice input.', h('span', { class: 'chip mono', text: (S.settings.shortcuts || {}).talk || '—' })),
      setRow('Emergency stop', 'Stops the agent and releases every key and button immediately. Esc twice does the same.', h('span', { class: 'chip mono', text: (S.settings.shortcuts || {}).stop || '—' })),
    ),
  );
}

// ------------------------------------------------------- settings: AI Providers
function providerCard(p) {
  const saved = p.key_env ? S.keysSaved.includes(p.key_env) : false;
  const active = S.settings.provider === p.id;
  const test = S.tested[p.id];
  const testing = !!(S.testing && S.testing[p.id]);
  const keyDraft = p.key_env ? (S.drafts.keys[p.key_env] || '') : '';
  const card = h('div', { class: 'prov-card' + (active ? ' active' : '') });

  const nameRow = h('div', { class: 'prov-name' }, p.name,
    active ? h('span', { class: 'chip accent', text: 'Active' }) : null,
    p.local ? h('span', { class: 'chip', text: 'Local' }) : null,
    p.scripted ? h('span', { class: 'chip', text: 'Demo' }) : null);
  const head = h('div', { class: 'prov-head' },
    h('div', null, nameRow, h('div', { class: 'prov-note', text: p.note || (p.key_env ? `API key: ${p.key_env}` : '') })),
    h('div', { class: 'set-control' },
      p.key_url ? h('button', { class: 'link-btn', onclick: () => openUrl(p.key_url) }, 'Get a key', icon('ext')) : null));

  const body = h('div', { class: 'prov-body' });
  let keyInputEl = null, baseInput = null;

  if (p.key_env) {
    const kc = keyControls(p.key_env, {
      name: p.name, testVendor: p.id,
      placeholder: 'Paste your ' + p.name + ' API key',
      onChanged: () => { delete S.tested[p.id]; },
    });
    keyInputEl = kc.row.querySelector('input');
    body.append(kc.row);
  }

  const statusRow = h('div', { class: 'prov-row' });
  let statusChip;
  if (testing) statusChip = h('span', { class: 'chip accent', text: 'Testing…' });
  else if (test && test.ok) statusChip = h('span', { class: 'chip ok' }, h('span', { class: 'dot' }), 'Connected');
  else if (test && !test.ok) statusChip = h('span', { class: 'chip err' }, h('span', { class: 'dot' }), 'Failed');
  else statusChip = h('span', { class: 'chip', text: saved || !p.key_env ? 'Not tested' : 'No key saved' });

  const testBtn = h('button', { class: 'btn sm', disabled: testing, onclick: async () => {
    S.testing = S.testing || {};
    S.testing[p.id] = true;
    if (S.view === 'settings') renderSettings();
    try {
      const res = await apiPost('/api/test', {
        vendor: p.id,
        key: (keyInputEl && keyInputEl.value.trim()) || undefined,
        base_url: (baseInput && baseInput.value.trim()) || undefined,
      });
      S.tested[p.id] = res;
    } catch (err) {
      S.tested[p.id] = { ok: false, detail: err.message };
    }
    delete S.testing[p.id];
    if (S.view === 'settings') renderSettings();
  } }, icon('refresh'), testing ? 'Testing…' : 'Test connection');

  const useBtn = active ? null : h('button', { class: 'btn sm primary', onclick: async () => {
    if (p.key_env && !S.keysSaved.includes(p.key_env)) {
      toast('warn', 'Save an API key for ' + p.name + ' first.');
      if (keyInputEl) keyInputEl.focus();
      return;
    }
    const model = p.default_model || S.settings.model || '';
    if (!model) {
      S.models.vendor = p.id; S.models.draftModel = ''; S.models.list = []; S.models.error = null;
      switchSettingsTab('models');
      toast('warn', 'Enter the model name for ' + p.name + ' on the Models page.');
      return;
    }
    try {
      S.models.vendor = p.id; S.models.draftModel = model; S.models.list = []; S.models.error = null;
      await saveSettings({ provider: p.id, model }, { note: p.name + ' is now the active provider.' });
      renderSettings();
    } catch (err) {}
  } }, 'Use this provider');

  statusRow.append(statusChip, testBtn, useBtn);
  body.append(statusRow);

  if (test) {
    const bits = [];
    if (test.latency_ms != null && test.ok) bits.push(`${test.latency_ms} ms`);
    if (test.detail) bits.push(test.detail);
    body.append(h('div', { class: 'prov-detail ' + (test.ok ? 'ok' : 'err'), text: bits.join(' · ') }));
  }

  if (!p.scripted) {
    const defaultBase = p.base_url || '';
    baseInput = h('input', { class: 'input mono', type: 'text', value: (S.settings.base_urls || {})[p.id] || '', placeholder: defaultBase ? 'Default: ' + defaultBase : 'Endpoint URL' });
    baseInput.addEventListener('change', async () => {
      const val = baseInput.value.trim().replace(/\/+$/, '');
      const cur = (S.settings.base_urls || {})[p.id] || '';
      if (val === cur) return;
      const urls = Object.assign({}, S.settings.base_urls || {});
      if (val) urls[p.id] = val; else delete urls[p.id];
      try {
        await saveSettings({ base_urls: urls }, { note: val ? `Custom endpoint saved for ${p.name}.` : `Endpoint reset to default for ${p.name}.` });
        delete S.tested[p.id];
        renderSettings();
      } catch (err) { baseInput.value = cur; }
    });
    const endpointLabel = h('div', { class: 'prov-note', text: 'Endpoint' + (p.local ? ' (local or self-hosted)' : ' override — leave empty for the default') });
    body.append(endpointLabel, h('div', { class: 'prov-row' }, baseInput));
  }

  card.append(head, body);
  return card;
}

// ---------------------------------------------- settings: Saved Providers (v1.2)
function provLib() {
  return (S.snap && S.snap.provider_library) || { library: { entries: [], auto_fallback: true, cooldown_s: 60 }, routing: { entries: [], primary: null, auto_fallback: true, cooldown_s: 60 }, active: null };
}
async function providerAction(payload) {
  try {
    const r = await apiPost('/api/providers', payload);
    if (r.library && S.snap) S.snap.provider_library = { library: r.library, routing: r.routing, active: r.active };
    if (S.view === 'settings') renderSettings();
    return r;
  } catch (e) { toast('error', e.message); return null; }
}
function providerHealthChip(entry, route) {
  if (!entry.enabled) return h('span', { class: 'chip', text: 'Disabled' });
  if (route && route.cooldown_left > 0) return h('span', { class: 'chip warn', text: 'Cooling down · ' + Math.ceil(route.cooldown_left) + 's' });
  const hs = (entry.health || {}).status;
  if (hs === 'ok') return h('span', { class: 'chip ok' }, h('span', { class: 'dot' }), 'Healthy');
  if (hs === 'error') return h('span', { class: 'chip err' }, h('span', { class: 'dot' }), 'Error');
  return h('span', { class: 'chip', text: 'Not tested' });
}
function providerEditor() {
  const ed = S.provEdit;
  if (!ed) return null;
  const isNew = !!ed.isNew;
  const cur = isNew ? { vendor: 'openai-compatible', custom: true, name: '', model: '', base_url: '', headers: '', auth: 'bearer', org: '', project: '' } : ed.entry;
  const vendorOpts = S.providers.filter(p => !p.scripted && p.id !== 'chatgpt').map(p => ({ id: p.id, name: p.name + (p.local ? ' (local / compatible)' : '') }));
  const typeSel = h('select', { class: 'select' });
  typeSel.append(h('option', { value: 'custom', text: 'Custom OpenAI-compatible endpoint', selected: cur.custom }));
  for (const p of vendorOpts) typeSel.append(h('option', { value: p.id, text: p.name, selected: !cur.custom && cur.vendor === p.id }));
  typeSel.disabled = !isNew;
  const nameIn = h('input', { class: 'input', type: 'text', value: cur.name || '', placeholder: 'Display name' });
  const modelIn = h('input', { class: 'input mono', type: 'text', value: cur.model || '', placeholder: 'Model id' });
  const baseIn = h('input', { class: 'input mono', type: 'text', value: cur.base_url || '', placeholder: 'https://host/v1 or http://127.0.0.1:8000/v1' });
  const keyIn = h('input', { class: 'input mono', type: 'password', value: '', placeholder: cur.key_saved ? 'Key saved — type a new key to replace it' : 'Paste API key (optional for local servers)', autocomplete: 'off' });
  const headersIn = h('textarea', { class: 'input mono', rows: 2, placeholder: 'Optional headers, one per line: X-Team: core' });
  headersIn.value = typeof cur.headers === 'string' ? cur.headers : Object.entries(cur.headers || {}).map(([k, v]) => k + ': ' + v).join('\n');
  const authSel = h('select', { class: 'select' });
  for (const a of [['bearer', 'Authorization: Bearer <key>'], ['x-api-key', 'x-api-key: <key>'], ['none', 'No authentication']]) authSel.append(h('option', { value: a[0], text: a[1], selected: (cur.auth || 'bearer') === a[0] }));
  const orgIn = h('input', { class: 'input mono', type: 'text', value: cur.org || '', placeholder: 'Optional (OpenAI organization)' });
  const projIn = h('input', { class: 'input mono', type: 'text', value: cur.project || '', placeholder: 'Optional (OpenAI project)' });
  const msg = h('div', { class: 'prov-detail' });
  function collect() {
    const custom = typeSel.value === 'custom';
    return {
      custom, vendor: custom ? 'openai-compatible' : typeSel.value, name: nameIn.value.trim(), model: modelIn.value.trim(),
      base_url: baseIn.value.trim().replace(/\/+$/, ''), key: keyIn.value.trim(), headers: custom ? headersIn.value : '',
      auth: custom ? authSel.value : 'bearer', org: orgIn.value.trim(), project: projIn.value.trim(),
    };
  }
  async function save(test) {
    const f = collect();
    let r;
    if (isNew) r = await providerAction(Object.assign({ action: 'add', enabled: true }, f));
    else r = await providerAction({ action: 'update', id: cur.id, key: f.key || undefined, changes: { name: f.name, model: f.model, base_url: f.base_url, headers: f.headers, auth: f.auth, org: f.org, project: f.project } });
    if (!r || r.ok === false) return;
    const id = isNew ? r.entry.id : cur.id;
    S.provEdit = null;
    if (test) {
      const t = await providerAction({ action: 'test', id });
      if (t) toast(t.ok ? 'ok' : 'error', (t.ok ? 'Connected: ' : 'Test failed: ') + (t.detail || ''));
    } else {
      toast('ok', 'Provider saved.');
      renderSettings();
    }
  }
  const saveBtn = h('button', { class: 'btn sm primary', onclick: () => save(false) }, 'Save provider');
  const saveTestBtn = h('button', { class: 'btn sm', onclick: () => save(true) }, icon('refresh'), 'Save & test connection');
  const cancelBtn = h('button', { class: 'btn sm ghost', onclick: () => { S.provEdit = null; renderSettings(); } }, 'Cancel');
  return h('div', { class: 'card wf-card', style: { margin: '10px 0' } },
    h('div', { class: 'card-head' }, h('div', { class: 'card-title', text: isNew ? 'Add provider' : 'Edit ' + (cur.name || 'provider') })),
    h('div', { class: 'form-grid' },
      setRow('Provider type', 'Built-in provider or any OpenAI-compatible endpoint.', typeSel, { stack: true }),
      setRow('Display name', 'Shown in your saved provider list.', nameIn, { stack: true }),
      setRow('Model', 'Exact model id the provider serves.', modelIn, { stack: true }),
      setRow('API base URL', 'Required for a custom endpoint. Local HTTP is allowed on this PC only.', baseIn, { stack: true }),
      setRow('API key', 'Stored encrypted with Windows DPAPI. Never shown again or written to disk in plain text.', keyIn, { stack: true }),
      setRow('Authentication', 'How the key is sent (custom endpoints).', authSel, { stack: true }),
      setRow('Custom headers', 'Optional. One per line, e.g. X-Team: core.', headersIn, { stack: true }),
      setRow('Organization ID', 'Optional.', orgIn, { stack: true }),
      setRow('Project ID', 'Optional.', projIn, { stack: true }),
    ),
    h('div', { class: 'prov-row' }, saveBtn, saveTestBtn, cancelBtn),
    msg,
  );
}
function renderProviderLibrary() {
  const lib = provLib();
  const entries = (lib.library && lib.library.entries) || [];
  const routes = {};
  for (const r of (lib.routing && lib.routing.entries) || []) routes[r.id] = r;
  const wrap = h('div', { class: 'set-section' });
  wrap.append(h('p', { class: 'set-intro', text: 'Saved providers hold several AI accounts at once. The first enabled provider is the Primary; the others are fallbacks in order. On quota, rate limit, auth, server or network failures Opendive moves to the next provider automatically and returns to the Primary when it is healthy again.' }));
  const primary = entries.find(e => routes[e.id] && routes[e.id].kind === 'primary');
  const active = entries.find(e => e.id === lib.active);
  const activeRoute = active ? routes[active.id] : null;
  const overview = h('div', { class: 'prov-row wrap' },
    h('span', { class: 'chip accent', text: 'Primary: ' + (primary ? primary.name : 'not set') }),
    h('span', { class: 'chip', text: 'Active: ' + (active ? active.name + ' · ' + (active.model || '—') : 'single-provider settings') }),
    activeRoute && activeRoute.health && activeRoute.health.last_error ? h('span', { class: 'chip err', text: 'Last error: ' + activeRoute.health.last_error })
      : h('span', { class: 'chip', text: 'Last request: ' + ((activeRoute && activeRoute.health && activeRoute.health.last_ok) || 'none yet') }),
  );
  const autoRow = h('div', { class: 'prov-row' },
    h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: !!lib.library.auto_fallback, onchange: (e) => providerAction({ action: 'settings', auto_fallback: e.target.checked }) }), h('span', { text: 'Automatic fallback and primary recovery' })),
    h('label', { class: 'prov-note', text: 'Cooldown (s): ' }),
    h('input', { class: 'input', type: 'number', min: '5', max: '3600', value: String(lib.library.cooldown_s || 60), style: { width: '90px' }, onchange: (e) => providerAction({ action: 'settings', cooldown_s: Number(e.target.value) || 60 }) }),
    h('button', { class: 'btn sm primary', onclick: () => { S.provEdit = { isNew: true }; renderSettings(); } }, 'Add provider'),
  );
  wrap.append(group('Provider routing', overview, autoRow));
  if (S.provEdit) wrap.append(providerEditor());
  const rows = [];
  entries.forEach((e, idx) => {
    const route = routes[e.id] || {};
    const hs = e.health || {};
    const statusChip = providerHealthChip(e, route);
    const info = h('div', { class: 'prov-note', text: (e.custom ? 'Custom OpenAI-compatible' : ((S.providers.find(p => p.id === e.vendor) || {}).name || e.vendor)) + ' · model ' + (e.model || '—') + (e.base_url ? ' · ' + e.base_url : '') + ' · key ' + (e.key_saved ? 'saved' : 'not saved') });
    const healthLine = h('div', { class: 'prov-detail ' + (hs.last_kind && route.cooldown_left > 0 ? 'err' : 'ok'), text: (route.kind === 'primary' ? 'Primary' : 'Fallback #' + idx) + ' · ' + (hs.last_error ? 'Last error (' + (hs.last_kind || 'error') + '): ' + hs.last_error : (hs.last_ok ? 'Last success: ' + hs.last_ok : 'No request yet')) + (route.cooldown_left > 0 ? ' · retry in ' + Math.ceil(route.cooldown_left) + 's' : '') });
    const btns = h('div', { class: 'prov-row wrap' },
      h('button', { class: 'btn sm', onclick: async () => { const t = await providerAction({ action: 'test', id: e.id }); if (t) toast(t.ok ? 'ok' : 'error', (t.ok ? 'Connected: ' : 'Test failed: ') + (t.detail || '')); } }, icon('refresh'), 'Test'),
      route.kind === 'primary' ? null : h('button', { class: 'btn sm primary', onclick: () => providerAction({ action: 'set_primary', id: e.id }) }, 'Set as primary'),
      idx > 0 ? h('button', { class: 'btn sm ghost', title: 'Move up (higher fallback priority)', onclick: () => providerAction({ action: 'move', id: e.id, delta: -1 }) }, '↑') : null,
      idx < entries.length - 1 ? h('button', { class: 'btn sm ghost', title: 'Move down', onclick: () => providerAction({ action: 'move', id: e.id, delta: 1 }) }, '↓') : null,
      h('button', { class: 'btn sm ghost', onclick: () => providerAction({ action: 'toggle', id: e.id, enabled: !e.enabled }) }, e.enabled ? 'Disable' : 'Enable'),
      h('button', { class: 'btn sm ghost', onclick: () => { S.provEdit = { isNew: false, entry: e }; renderSettings(); } }, 'Edit'),
      h('button', { class: 'btn sm danger', onclick: async () => { const ok = await dialog({ title: 'Delete ' + e.name + '?', text: 'Its saved configuration and key are removed from this PC.', okText: 'Delete', danger: true, icon: 'trash' }); if (ok) providerAction({ action: 'delete', id: e.id }); } }, 'Delete'),
    );
    rows.push(h('div', { class: 'card wf-card', style: { margin: '8px 0' } },
      h('div', { class: 'card-head' }, h('div', { class: 'card-title', text: e.name }), statusChip),
      info, healthLine, btns,
    ));
  });
  if (!rows.length) rows.push(noteBox('No saved providers yet. Add a provider to keep several accounts and fallbacks ready. Until then the classic provider cards below set the single active provider.', '', 'info'));
  wrap.append(group('Saved providers', ...rows));
  return wrap;
}

function renderProviders() {
  const wrap = h('div', { class: 'set-section' });
  wrap.append(h('p', { class: 'set-intro', text: 'Connect the AI provider you already use. Keys are encrypted with Windows DPAPI for your Windows account and are never written to settings files or logs. A provider only shows Connected after a real test request succeeds.' }));
  wrap.append(renderProviderLibrary());
  wrap.append(noteBox('Opendive asks before sensitive actions and asks for your explicit permission before Drive mode. Choose one provider as active; all other saved keys stay available for speech, voice and safety roles.', '', 'shield'));
  for (const p of S.providers) wrap.append(providerCard(p));
  wrap.append(group('Extra keys for speech and live voice',
    setRow('Groq API key', 'Used when you pick Groq speech-to-text in Voice & Speech. Account: GROQ_API_KEY', keyControls('GROQ_API_KEY', { name: 'Groq', testVendor: 'groq' }).row, { stack: true }),
    setRow('DashScope API key', 'Used when you pick Qwen Omni live voice. Account: DASHSCOPE_API_KEY', keyControls('DASHSCOPE_API_KEY', { name: 'DashScope', testVendor: 'dashscope' }).row, { stack: true }),
  ));
  return wrap;
}

// ------------------------------------------------------------ settings: Models
function renderModels() {
  const m = S.models;
  if (!m.vendor) { m.vendor = S.settings.provider; m.draftModel = S.settings.model || ''; }
  const wrap = h('div', { class: 'set-section' });
  wrap.append(h('p', { class: 'set-intro', text: 'Pick the model that plans and acts, and the models that fill the agent\'s other roles. The active model restarts the brain when you apply it.' }));

  const provSel = h('select', { class: 'select' });
  for (const p of S.providers) provSel.append(h('option', { value: p.id, selected: m.vendor === p.id, text: p.name + (p.local ? ' (local)' : '') }));
  provSel.addEventListener('change', () => {
    m.vendor = provSel.value;
    const p = S.providers.find(x => x.id === m.vendor);
    m.draftModel = (p && p.default_model) || '';
    m.list = []; m.error = null;
    renderSettings();
  });

  const modelInput = h('input', { class: 'input mono', type: 'text', value: m.draftModel || '', placeholder: 'Provider model id, e.g. anthropic/claude-haiku-5.5', list: 'modelOptions' });
  modelInput.addEventListener('input', () => { m.draftModel = modelInput.value; });
  const datalist = h('datalist', { id: 'modelOptions' });
  for (const mm of m.list) datalist.append(h('option', { value: mm.id, text: mm.name || mm.id }));

  const loadBtn = h('button', { class: 'btn sm', disabled: m.loading, onclick: async () => {
    m.loading = true; m.error = null;
    if (S.view === 'settings') renderSettings();
    try {
      const res = await apiPost('/api/models', { vendor: m.vendor });
      m.list = res.models || [];
      m.error = res.ok ? (m.list.length ? '' : 'The provider returned no models.') : (res.detail || 'Could not load models.');
      if (res.ok && !m.draftModel && m.list.length) m.draftModel = m.list[0].id;
    } catch (err) { m.error = err.message; }
    m.loading = false;
    if (S.view === 'settings') renderSettings();
  } }, icon('refresh'), m.loading ? 'Loading…' : 'Load models');

  const applyBtn = h('button', { class: 'btn primary', onclick: async () => {
    const model = (m.draftModel || '').trim();
    const allowBlank = ['fake', 'chatgpt'].includes(m.vendor);
    if (!model && !allowBlank) { toast('warn', 'Enter a model name first.'); modelInput.focus(); return; }
    applyBtn.disabled = true;
    try {
      const finalModel = model || (m.vendor === 'fake' ? 'demo' : 'default');
      await saveSettings({ provider: m.vendor, model: finalModel }, { note: 'Active model: ' + m.vendor + ' · ' + finalModel });
      m.draftModel = finalModel;
      renderSettings();
    } catch (err) { applyBtn.disabled = false; }
  } }, 'Apply model');

  const pickRow = h('div', { class: 'prov-row' },
    provSel,
    h('div', { class: 'prov-row', style: { flex: '1', minWidth: '220px' } }, modelInput, datalist, loadBtn, applyBtn));
  const statusLine = h('div', { class: 'prov-row' });
  statusLine.append(h('span', { class: 'chip ' + (S.settings.provider === 'fake' ? 'warn' : 'ok'), text: 'Active: ' + ((S.providers.find(x => x.id === S.settings.provider) || {}).name || S.settings.provider) + ' · ' + (S.settings.model || '—') }));
  if (m.error) statusLine.append(h('span', { class: 'prov-detail err', text: m.error }));
  else if (m.list.length) statusLine.append(h('span', { class: 'prov-detail ok', text: m.list.length + ' model(s) loaded — pick one in the list or type any id' }));

  wrap.append(group('Active model',
    setRow('Provider and model', 'Models load from the real provider API with your saved key. For local servers, enter the exact model id the server serves.', pickRow, { stack: true }),
    setRow('', '', statusLine, { stack: true }),
  ));
  wrap.append(group('Agent roles',
    selectRow('Decision and risk model', 'Checks each planned action before it runs. The offline checker needs no key and stays on this PC.', 'decider',
      (S.snap.safety_models || []).map(x => ({ value: x.id, label: x.name }))),
    selectRow('Speech-to-text model', 'Turns your spoken instructions into text for hold-to-talk and spoken tasks.', 'stt',
      (S.snap.stt_choices || []).map(x => ({ value: x.id, label: x.name }))),
    selectRow('Live voice and screen model', 'Streams your microphone and screen to a real-time voice model when you press Go Live.', 'live_provider',
      (S.snap.live_choices || []).map(x => ({ value: x.id, label: x.name }))),
  ));
  const s = S.settings;
  const missing = [];
  const need = (spec, label) => {
    if (!spec || spec === 'off' || spec === 'local') return;
    const vendor = String(spec).split(':')[0];
    const env = keyEnvFor(vendor);
    if (env && !S.keysSaved.includes(env)) missing.push(`${label} needs ${env}`);
  };
  need(s.stt, 'Speech-to-text'); need(s.live_provider, 'Live voice'); need(s.decider, 'The safety model');
  if (missing.length) wrap.append(noteBox(missing.join(' · ') + '. Add the key on the AI Providers page.', 'warn', 'alert'));
  if (s.provider === 'fake') wrap.append(noteBox('The scripted demo provider always runs in dry run or guide. Pick a real provider above to plan real tasks.', '', 'info'));
  return wrap;
}

// ------------------------------------------------------------- settings: Voice
function renderVoice() {
  loadVoices();
  const wrap = h('div', { class: 'set-section' });
  wrap.append(h('p', { class: 'set-intro', text: 'Talk to Opendive instead of typing, and let it read its answers back. Voice input uses your real speech-to-text provider; Live streams audio in both directions.' }));
  const sttOptions = (S.snap.stt_choices || []).map(x => ({ value: x.id, label: x.name }));
  const liveOptions = (S.snap.live_choices || []).map(x => ({ value: x.id, label: x.name }));

  const voiceOptions = [{ value: '', label: 'System default voice' }].concat(S.voices.map(v => ({ value: v.name, label: `${v.name} (${v.lang})` })));
  const voiceSel = h('select', { class: 'select' });
  for (const o of voiceOptions) voiceSel.append(h('option', { value: o.value, selected: (S.settings.voice_name || '') === o.value, text: o.label }));
  voiceSel.addEventListener('change', async () => { try { await saveSettings({ voice_name: voiceSel.value }); } catch (e) { renderSettings(); } });

  wrap.append(group('Speaking to Opendive',
    selectRow('Speech-to-text model', 'Used for the Hold to talk button and the talk shortcut. Off disables spoken instructions.', 'stt', sttOptions),
    textRow('Recognition language', 'Optional language hint such as en, fr or de. Leave empty for automatic.', 'stt_language', { placeholder: 'auto', cls: 'short' }),
    selectRow('Live voice and screen', 'Real-time voice conversation with screen context. Press Go Live on the Assistant page to start it. Requires the provider key.', 'live_provider', liveOptions),
  ));

  const voiceCount = S.voices.length;
  wrap.append(group('Hearing Opendive',
    toggleRow('Speak answers aloud', 'Read Opendive\'s replies with a Windows voice. Live voice plays the model\'s own audio instead.', 'voice_replies'),
    setRow('Windows voice', voiceCount ? 'Voices installed on this PC.' : 'No extra voices reported yet; the system default is used.', voiceSel, { wrap: true }),
    rangeRow('Speaking rate', 'How fast answers are read aloud.', 'voice_rate', { min: 0.5, max: 1.7, step: 0.05, format: v => Number(v).toFixed(2) + '×' }),
    setRow('Test the voice', 'Speaks a sample sentence with the current voice and rate.', h('button', { class: 'btn sm', onclick: testVoice }, icon('volume'), 'Test voice')),
  ));

  const s = S.settings;
  const missing = [];
  const check = (spec, label) => {
    if (!spec || spec === 'off') return;
    const vendor = String(spec).split(':')[0];
    const env = keyEnvFor(vendor);
    if (env && !S.keysSaved.includes(env)) missing.push(`${label} needs ${env}`);
  };
  check(s.stt, 'Speech-to-text'); check(s.live_provider, 'Live voice');
  if (missing.length) wrap.append(noteBox(missing.join(' · ') + '. Save the key on the AI Providers page.', 'warn', 'alert'));
  wrap.append(noteBox('How to talk: hold the mic button on the Assistant page, or press the talk shortcut (default Ctrl+Alt+Q) to start and stop once. Press Go Live for a continuous full-duplex conversation. Your words appear live in Activity and in the overlay caption.', '', 'mic'));
  return wrap;
}

// ------------------------------------------------- settings: Computer Control
function renderControl() {
  const wrap = h('div', { class: 'set-section' });
  wrap.append(h('p', { class: 'set-intro', text: 'Opendive plans each step from what it sees on screen and acts through real Windows input. Pick how much it may do.' }));

  const modes = [
    { value: 'dry-run', title: 'Dry run', desc: 'Plans every click, key and wait. Sends nothing to your apps.' },
    { value: 'guide', title: 'Guide', desc: 'Watches and explains each step on the overlay. Sends no input.' },
    { value: 'drive', title: 'Drive', desc: 'Moves the real cursor, clicks, types and scrolls.' },
  ];
  const explain = h('div', { class: 'mode-explain' });
  const refreshExplain = () => $$('div', explain).forEach(el => el.classList.toggle('on', el.dataset.mode === S.settings.mode));
  for (const mo of modes) explain.append(h('div', { dataset: { mode: mo.value } }, h('b', { text: mo.title }), mo.desc));
  refreshExplain();

  const modeSel = h('select', { class: 'select' });
  for (const mo of modes) modeSel.append(h('option', { value: mo.value, selected: S.settings.mode === mo.value, text: mo.title + ' — ' + mo.desc }));
  modeSel.addEventListener('change', async () => {
    const want = modeSel.value; modeSel.value = S.settings.mode;
    await setMode(want); refreshExplain();
  });

  wrap.append(group('Control mode',
    setRow('Mode', 'Drive needs your permission. Dry run and Guide never post input.', modeSel),
    setRow('', '', explain, { stack: true }),
  ));
  wrap.append(group('Real control',
    toggleRow('Allow mouse and keyboard control', 'Permission for Drive mode. Turning it off also returns the mode to Dry run.', 'drive_consent', async (checked, input) => {
      if (checked) {
        if (!(await requestConsent())) return false;
        try { await saveSettings({ drive_consent: true }); input.checked = true; refreshExplain(); if (S.view === 'settings') renderSettings(); } catch (e) { return false; }
      } else {
        const patch = { drive_consent: false };
        if (S.settings.mode === 'drive') patch.mode = 'dry-run';
        try { await saveSettings(patch); input.checked = false; toast('ok', 'Computer control is off. Opendive can no longer move the mouse or type.'); if (S.view === 'settings') renderSettings(); } catch (e) { return false; }
      }
    }),
    toggleRow('Confirm sensitive actions', 'Opendive pauses and asks, with a countdown, before actions like sending, deleting, buying or changing settings.', 'confirmations'),
    toggleRow('Risk check before each action', 'Runs the safety model (Models → Decision and risk model) on every step and blocks harmful ones.', 'safety_check'),
    toggleRow('Remember app notes', 'Lets Opendive keep short notes about how apps behaved to plan better next time.', 'app_notes'),
  ));

  // Private mode
  const privateOn = S.settings.capture === 'app';
  const pickerOpen = privateOn || S._pickApp;
  const windowRows = (S.windows || []).map(w => ({ value: w.app, label: `${w.name} — ${w.title ? w.title.slice(0, 48) : 'window'}` }));
  const seen = new Set();
  const winOptions = windowRows.filter(o => { if (seen.has(o.value)) return false; seen.add(o.value); return true; });
  const appSel = h('select', { class: 'select' });
  appSel.append(h('option', { value: '', text: 'Choose an app…', selected: !S.settings.target_app }));
  for (const o of winOptions) appSel.append(h('option', { value: o.value, selected: S.settings.target_app === o.value, text: o.label }));
  appSel.addEventListener('change', async () => {
    if (!appSel.value) return;
    try { S._pickApp = false; await saveSettings({ capture: 'app', target_app: appSel.value }, { note: 'Private mode: Opendive now only captures and controls ' + appSel.value + '.' }); renderSettings(); }
    catch (e) { appSel.value = ''; }
  });
  const refreshBtn = h('button', { class: 'btn sm', onclick: async () => {
    try { const st = await apiGet('/api/state'); S.windows = st.windows || []; S.displays = st.displays || []; renderSettings(); toast('ok', 'Window list refreshed', { timeout: 1800 }); } catch (e) { toast('error', e.message); }
  } }, icon('refresh'), 'Refresh apps');

  const privateRows = [];
  if (privateOn) {
    privateRows.push(noteBox('Private mode is on. Opendive sees only the chosen app\'s window, ignores other apps, and Drive refuses to act outside it.', 'ok', 'lock'));
    privateRows.push(setRow('Target app', 'Captured screen region and allowed foreground app. Start the app first, then refresh the list.', h('div', { class: 'prov-row' }, appSel, refreshBtn), { stack: true }));
    privateRows.push(setRow('Stop private mode', 'Return to capturing and controlling the whole screen.', h('button', { class: 'btn sm', onclick: async () => { try { await saveSettings({ capture: 'screen' }, { note: 'Private mode is off.' }); renderSettings(); } catch (e) {} } }, 'Stop private mode')));
  } else if (pickerOpen) {
    privateRows.push(setRow('Private mode — choose an app', 'Pick the app Opendive may capture and control. Nothing changes until you pick one.', h('div', { class: 'prov-row' }, appSel, refreshBtn), { stack: true }));
    privateRows.push(setRow('Cancel', 'Keep capturing the whole screen.', h('button', { class: 'btn sm', onclick: () => { S._pickApp = false; renderSettings(); } }, 'Cancel')));
  } else {
    privateRows.push(setRow('Private mode — one app only', 'Capture and control a single application window instead of the whole desktop. Good for banking, email or a browser you keep private.', h('button', { class: 'btn sm', onclick: async () => {
      try { const st = await apiGet('/api/state'); S.windows = st.windows || []; } catch (e) {}
      if (!(S.windows || []).length) { toast('warn', 'No visible app windows found. Open an app, then try again.'); return; }
      S._pickApp = true;
      renderSettings();
    } }, icon('lock'), 'Choose an app…')));
  }
  wrap.append(group('Private mode', privateRows));
  wrap.append(noteBox('Windows blocks simulated input to apps that run as administrator unless Opendive also runs as administrator. Stop always releases held keys and buttons.', '', 'info'));
  return wrap;
}

// ------------------------------------------------------ settings: Screen Capture
function renderCapture() {
  const displays = (S.displays && S.displays.length) ? S.displays : [{ id: 0, width: 0, height: 0, main: true }];
  const dispOptions = displays.map(d => ({ value: String(d.id), label: `Display ${d.id + 1}${d.main ? ' (main)' : ''}${d.width ? ` — ${d.width}×${d.height}` : ''}` }));
  const dispSel = h('select', { class: 'select' });
  for (const o of dispOptions) dispSel.append(h('option', { value: o.value, selected: Number(S.settings.display) === Number(o.value), text: o.label }));
  dispSel.addEventListener('change', async () => { try { await saveSettings({ display: parseInt(dispSel.value, 10) }); } catch (e) { dispSel.value = String(S.settings.display); } });

  return h('div', { class: 'set-section' },
    h('p', { class: 'set-intro', text: 'Opendive captures only the display you choose, downsizes the frame for the model and sends it over loopback to its brain. The preview on the Assistant page shows exactly what is sent.' }),
    group('Source',
      setRow('Display', 'The monitor Opendive looks at. Multi-monitor setups list each display.', dispSel),
      setRow('Capture status', 'Reported by the capture thread after each session start.', h('span', { class: 'chip mono', text: (S.snap.capture_note || 'Ready') })),
    ),
    group('Quality and speed',
      rangeRow('Frames per second', 'How often a new frame is sent while Opendive works. Lower uses less CPU.', 'fps', { min: 1, max: 15, step: 1, int: true, format: v => v + ' fps' }),
      selectRow('Largest frame edge', 'Downscale limit in pixels. 1280 keeps detail readable for most models at lower cost.', 'max_edge', [
        { value: 960, label: '960 px — lightest' }, { value: 1280, label: '1280 px — balanced' }, { value: 1600, label: '1600 px — detailed' }, { value: 1920, label: '1920 px — sharpest' },
      ], { number: true }),
      rangeRow('JPEG quality', 'Higher quality means sharper text and larger frames.', 'jpeg_quality', { min: 40, max: 95, step: 5, int: true, format: v => v + '%' }),
    ),
  );
}

// ---------------------------------------------------- settings: Safety & Permissions
function renderSafety() {
  const wrap = h('div', { class: 'set-section' });
  wrap.append(h('p', { class: 'set-intro', text: 'You stay in control. Opendive stops the moment you ask it to, asks before sensitive actions and yields when you take the mouse.' }));
  wrap.append(group('Sensitive actions',
    toggleRow('Confirm before sensitive actions', 'Pauses and asks with a countdown before sending, deleting, buying, closing without saving or changing settings.', 'confirmations'),
    toggleRow('Allow mouse and keyboard control', 'Permission for Drive mode. Off means Opendive can only plan or guide.', 'drive_consent', async (checked) => {
      if (checked) {
        if (!(await requestConsent())) return false;
        try { await saveSettings({ drive_consent: true }); renderSettings(); } catch (e) { return false; }
      } else {
        const patch = { drive_consent: false };
        if (S.settings.mode === 'drive') patch.mode = 'dry-run';
        try { await saveSettings(patch); renderSettings(); } catch (e) { return false; }
      }
    }),
    toggleRow('Risk check before each action', 'The safety model reviews every planned step and blocks harmful ones.', 'safety_check'),
    toggleRow('Remember app notes', 'Lets Opendive keep short notes about apps to plan better next time.', 'app_notes'),
  ));
  wrap.append(group('Limits',
    textRow('Task time limit (seconds)', 'Opendive stops planning after this many seconds in one task. Between 5 and 3600.', 'max_seconds', { number: true, cls: 'num', fallback: 120 }),
    textRow('Maximum turns', 'Upper limit on planning turns per task. 0 means the engine default. Up to 100.', 'max_turns', { number: true, cls: 'num', fallback: 0 }),
  ));
  wrap.append(group('Emergency control',
    setRow('Stop button', 'On the Assistant page. Stops the current task and releases every held key or mouse button immediately.', h('span', { class: 'chip err', text: 'Always available' })),
    setRow('Esc twice', 'Press Escape twice on your keyboard to stop from anywhere on the desktop.', h('span', { class: 'chip mono', text: 'Esc Esc' })),
    setRow('Emergency shortcut', 'Works from any app while Opendive runs.', h('span', { class: 'chip mono', text: (S.settings.shortcuts || {}).stop || '—' })),
    setRow('Take back the mouse', 'In Drive mode, moving the mouse yourself stops the task and hands control back to you at once.', h('span', { class: 'chip', text: 'Automatic' })),
  ));
  wrap.append(group('Permissions and privacy',
    h('div', { class: 'check-list' },
      h('div', { class: 'check-row' }, h('div', null, h('b', { text: 'Screen capture' }), h('span', { text: 'Uses the desktop capture API. No system permission prompt is needed.' })), h('span', { class: 'chip ok', text: 'Ready' })),
      h('div', { class: 'check-row' }, h('div', null, h('b', { text: 'Mouse and keyboard input' }), h('span', { text: 'Uses Windows SendInput. Apps running as administrator need Opendive to run as administrator.' })), h('span', { class: 'chip ok', text: 'Ready' })),
      h('div', { class: 'check-row' }, h('div', null, h('b', { text: 'Microphone' }), h('span', { text: 'Windows asks the first time you hold the mic button or press Go Live.' })), h('span', { class: 'chip', text: 'On first use' })),
      h('div', { class: 'check-row' }, h('div', null, h('b', { text: 'API keys' }), h('span', { text: 'Encrypted with Windows DPAPI for your user account. Never stored in plain text.' })), h('span', { class: 'chip ok', text: 'Protected' })),
      h('div', { class: 'check-row' }, h('div', null, h('b', { text: 'Brain connection' }), h('span', { text: 'The brain runs as a hidden child process and listens only on 127.0.0.1 with an owner token.' })), h('span', { class: 'chip ok', text: 'Local' })),
    ),
  ));
  return wrap;
}

// ---------------------------------------------------- settings: Keyboard Shortcuts
function shortcutToParts(text) { return String(text || '').split('+').map(s => s.trim()).filter(Boolean); }
function comboFromEvent(e) {
  const mods = [];
  if (e.ctrlKey) mods.push('Ctrl');
  if (e.altKey) mods.push('Alt');
  if (e.shiftKey) mods.push('Shift');
  if (e.metaKey) mods.push('Win');
  let key = e.key;
  if (['Control', 'Alt', 'Shift', 'Meta', 'OS', 'AltGraph'].includes(key)) return null;
  const map = { ' ': 'Space', 'Escape': 'Esc', 'ArrowUp': 'Up', 'ArrowDown': 'Down', 'ArrowLeft': 'Left', 'ArrowRight': 'Right', 'Enter': 'Enter', 'Tab': 'Tab', 'Backspace': 'Backspace', 'Delete': 'Delete', 'Insert': 'Insert', 'Home': 'Home', 'End': 'End', 'PageUp': 'PageUp', 'PageDown': 'PageDown' };
  if (map[key]) key = map[key];
  else if (key.length === 1 && /[a-z0-9]/i.test(key)) key = key.toUpperCase();
  else if (/^F([1-9]|1\d|2[0-4])$/.test(key)) { /* keep */ }
  else return null;
  const isF = /^F\d{1,2}$/.test(key);
  if (!mods.length && !isF) return null;
  return [...mods, key].join('+');
}

function renderShortcuts() {
  const sc = S.settings.shortcuts || {};
  const rows = [
    { name: 'talk', title: 'Talk to Opendive', desc: 'Start and stop voice input from any app.' },
    { name: 'stop', title: 'Emergency stop', desc: 'Stops the agent immediately and releases every key and button.' },
    { name: 'open', title: 'Open Opendive', desc: 'Bring the Opendive window to the front.' },
  ];
  const controls = [];
  for (const r of rows) {
    const rec = S.recordingShortcut === r.name;
    const input = h('input', { class: 'input mono shortcut-rec' + (rec ? ' recording' : ''), readonly: true, value: rec ? 'Press keys…' : (sc[r.name] || 'Not set'), title: 'Click, then press the new key combination. Esc cancels.' });
    const clearBtn = h('button', { class: 'btn sm ghost', text: 'Clear', title: 'Disable this shortcut', onclick: async () => {
      S.recordingShortcut = null;
      const next = Object.assign({}, S.settings.shortcuts); next[r.name] = '';
      try { await saveSettings({ shortcuts: next }, { note: r.title + ' shortcut cleared.' }); } catch (e) {}
      if (S.view === 'settings') renderSettings();
    } });
    input.addEventListener('click', () => { S.recordingShortcut = rec ? null : r.name; renderSettings(); const el = $$('.shortcut-rec')[rows.indexOf(r)]; if (el) el.focus(); });
    input.addEventListener('keydown', async (e) => {
      if (!rec) return;
      e.preventDefault(); e.stopPropagation();
      if (e.key === 'Escape') { S.recordingShortcut = null; renderSettings(); return; }
      const combo = comboFromEvent(e);
      if (!combo) return;
      S.recordingShortcut = null;
      const next = Object.assign({}, S.settings.shortcuts); next[r.name] = combo;
      try { await saveSettings({ shortcuts: next }, { note: r.title + ': ' + combo }); } catch (err) {}
      if (S.view === 'settings') renderSettings();
    });
    controls.push(setRow(r.title, r.desc, h('div', { class: 'set-control wrap' }, input, clearBtn), { wrap: true }));
  }
  const wrap = h('div', { class: 'set-section' });
  wrap.append(h('p', { class: 'set-intro', text: 'Global shortcuts work even when Opendive is in the background. Click a shortcut box, then press the new combination (Ctrl, Alt, Shift or Win plus a key). Esc cancels recording.' }));
  wrap.append(group('Global shortcuts', controls));
  if (S.hotkeyNotes && S.hotkeyNotes.length) {
    wrap.append(noteBox(S.hotkeyNotes.join('\n'), 'warn', 'alert'));
  }
  wrap.append(setRow('Reset to defaults', 'Restores Ctrl+Alt+Q (talk), Ctrl+Alt+End (stop) and Ctrl+Alt+O (open).', h('button', { class: 'btn sm', onclick: async () => {
    S.recordingShortcut = null;
    try { await saveSettings({ shortcuts: { talk: 'Ctrl+Alt+Q', stop: 'Ctrl+Alt+End', open: 'Ctrl+Alt+O' } }, { note: 'Shortcuts reset.' }); } catch (e) {}
    if (S.view === 'settings') renderSettings();
  } }, 'Reset shortcuts')));
  wrap.append(noteBox('If another app already owns a shortcut, Windows does not deliver it to Opendive. A warning appears above with the conflicting combination; pick another one.', '', 'info'));
  return wrap;
}

// ------------------------------------------------------------ settings: Advanced
function renderAdvanced() {
  const snap = S.snap || {};
  const logText = (snap.brain_log || []).join('\n') || 'No log lines yet.';
  const pre = h('pre', { class: 'log-pre', id: 'brainLogPre', text: logText });
  const wrap = h('div', { class: 'set-section' });
  wrap.append(h('p', { class: 'set-intro', text: 'Diagnostics and low-level options. Normal use does not need anything on this page.' }));
  wrap.append(group('Opendive brain',
    setRow('Status', 'The brain is a hidden child process of this app. It stops when the app closes.', h('span', { class: 'chip ' + (snap.connected ? 'ok' : snap.status === 'error' ? 'err' : 'warn'), text: snap.connected ? 'Connected' : (snap.status || 'starting') })),
    setRow('Session', 'Current brain session id.', h('span', { class: 'mono-text', text: snap.session || '—' })),
    setRow('Brain', 'Model provider and port the brain reports.', h('span', { class: 'mono-text', text: (snap.brain || '—') + (snap.port ? ' · :' + snap.port : '') })),
    setRow('Restart brain', 'Stops and starts the brain with the current settings and keys.', h('button', { class: 'btn sm', onclick: async () => { try { await apiPost('/api/restart'); toast('info', 'Opendive is restarting its brain…'); } catch (e) { toast('error', e.message); } } }, icon('refresh'), 'Restart brain')),
    setRow('Brain log', 'Last lines written by the brain process. Useful when a provider request fails.', h('div', { style: { width: '100%' } }, pre), { stack: true }),
  ));
  wrap.append(group('Storage',
    setRow('Settings folder', 'Settings, encrypted keys and logs stay on this PC.', h('div', { class: 'set-control wrap' }, h('span', { class: 'mono-text', text: snap.app_dir || '' }), h('button', { class: 'btn sm', onclick: () => apiPost('/api/open-folder').catch(e => toast('error', e.message)) }, 'Open folder')), { stack: true }),
    setRow('Settings file', 'Human-readable settings. API keys are not stored here.', h('span', { class: 'mono-text', text: (snap.app_dir || '') + '\\settings.json' })),
    setRow('Python', 'Interpreter running Opendive and its brain.', h('span', { class: 'mono-text', text: snap.python || '—' })),
    setRow('Reset all settings', 'Returns every setting on all pages to its default. Saved API keys are kept.', h('button', { class: 'btn sm danger', onclick: async () => {
      const ok = await dialog({ title: 'Reset all settings?', text: 'Every setting returns to its default, including the active provider, mode, overlay, voice and shortcuts. Saved API keys are kept. The brain restarts once.', okText: 'Reset settings', danger: true, icon: 'alert' });
      if (!ok) return;
      try { const r = await apiPost('/api/reset'); S.settings = r.settings; if (S.snap) S.snap.settings = r.settings; S.models.init = false; updateTopbar(); renderModeUI(); toast('ok', 'Settings reset to defaults.'); renderSettings(); } catch (e) { toast('error', e.message); }
    } }, 'Reset settings')),
  ));
  wrap.append(group('Advanced overrides',
    textRow('Pointer lane', 'Optional pointer lane for pointer-capable models. Leave empty to use the default.', 'pointer', { placeholder: 'default' }),
  ));
  return wrap;
}

// --------------------------------------------------------------- settings: About
function renderAbout() {
  const snap = S.snap || {};
  const wrap = h('div', { class: 'set-section' });
  const hero = h('div', { class: 'set-group' },
    h('div', { class: 'about-hero' },
      h('div', { class: 'about-logo' }, h('div', { html: '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5c3.2 3.4 4.8 6.6 4.8 9.7a4.8 4.8 0 0 1-9.6 0c0-3.1 1.6-6.3 4.8-9.7Z"/><path d="M12 21v-4"/></svg>' })),
      h('div', null, h('h2', { text: 'Opendive Desktop' }), h('p', { text: 'Version ' + (snap.version || '1.1.0') + ' · Windows' })),
    ),
  );
  wrap.append(h('p', { class: 'set-intro', text: 'Opendive is a computer-use agent that sees your screen and acts on it. This desktop app is built on the Opendive engine (originally Freefall) and gives it a native Windows home: one window, no terminals, secure keys, real input, a cursor-following overlay and voice.' }));
  wrap.append(hero);
  wrap.append(group('Links',
    setRow('Website', 'Product site and guides.', h('button', { class: 'btn sm', onclick: () => openUrl('https://opendive-ai.vercel.app/') }, icon('globe'), 'opendive-ai.vercel.app')),
    setRow('Source code', 'This project on GitHub.', h('button', { class: 'btn sm', onclick: () => openUrl('https://github.com/Alshahriar-07/Opendive') }, 'GitHub')),
    setRow('Upstream', 'Freefall, the original project.', h('button', { class: 'btn sm', onclick: () => openUrl('https://github.com/walidboulanouar/freefall') }, 'Freefall')),
  ));
  const hk = (snap.hotkey_notes || []).length ? snap.hotkey_notes.join('; ') : 'No conflicts';
  wrap.append(group('Diagnostics',
    h('dl', { class: 'kv' },
      h('dt', { text: 'Session' }), h('dd', { text: snap.session || '—' }),
      h('dt', { text: 'Brain' }), h('dd', { text: (snap.brain || '—') + (snap.port ? ' · port ' + snap.port : '') }),
      h('dt', { text: 'Provider' }), h('dd', { text: (S.settings.provider || '—') + ' · ' + (S.settings.model || '—') }),
      h('dt', { text: 'Mode' }), h('dd', { text: effectiveMode() }),
      h('dt', { text: 'Overlay' }), h('dd', { text: snap.overlay_error ? 'Error: ' + snap.overlay_error : 'Running' }),
      h('dt', { text: 'Hotkeys' }), h('dd', { text: hk }),
      h('dt', { text: 'Capture' }), h('dd', { text: snap.capture_note || 'Ready' }),
      h('dt', { text: 'Data folder' }), h('dd', { text: snap.app_dir || '—' }),
      h('dt', { text: 'Python' }), h('dd', { text: snap.python || '—' }),
    ),
  ));
  wrap.append(group('License', setRow('Opendive', 'MIT License. Interface fonts: Geist and Geist Mono (SIL OFL 1.1).', h('span', { class: 'chip', text: 'MIT' }))));
  return wrap;
}

const RENDERERS = {
  general: renderGeneral, providers: renderProviders, models: renderModels, voice: renderVoice,
  control: renderControl, capture: renderCapture, safety: renderSafety, shortcuts: renderShortcuts,
  advanced: renderAdvanced, about: renderAbout,
};

// ===================================================================== Chat
const TASK_STATE_LABEL = { queued: 'queued', active: 'running', running: 'running', done: 'done', stopped: 'stopped', needs_input: 'needs you' };
const RUN_STATE_LABEL = { running: 'running', ok: 'done', error: 'failed', stopped: 'stopped' };
function fmtClock(ts) { try { return new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); } catch (e) { return ''; } }
function fmtWhen(ts) { if (!ts) return '—'; try { return new Date(ts * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }); } catch (e) { return '—'; } }
function describeScheduleJs(s) {
  if (!s) return 'Schedule';
  const tz = s.timezone || 'local';
  const tzl = tz === 'local' ? 'local time' : (String(tz).toUpperCase() === 'UTC' ? 'UTC' : 'UTC' + tz);
  if (s.schedule_kind === 'interval') {
    const m = Number(s.interval_minutes) || 0;
    if (m % 60 === 0 && m >= 60) { const n = m / 60; return `Every ${n === 1 ? 'hour' : n + ' hours'}`; }
    return `Every ${m === 1 ? 'minute' : m + ' minutes'}`;
  }
  if (s.schedule_kind === 'daily') return `Every day at ${s.time_of_day || '09:00'} (${tzl})`;
  if (s.schedule_kind === 'weekly') {
    const names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    const days = (s.weekdays || []).map(d => names[d]).filter(Boolean).join(', ');
    return `Every ${days} at ${s.time_of_day || '09:00'} (${tzl})`;
  }
  if (s.schedule_kind === 'once') return `Once on ${fmtWhen(s.run_at)} (${tzl})`;
  return 'Schedule';
}
function chatMessageEl(m) {
  const meta = m.meta || {};
  if (m.kind === 'task') {
    const state = String(meta.state || '');
    const cls = state === 'done' ? 'ok' : state === 'stopped' ? 'warn' : state === 'needs_input' ? 'accent' : state === 'active' || state === 'running' ? 'accent' : '';
    return h('div', { class: 'chat-card task' },
      h('div', { class: 'chat-card-ico' }, icon('check')),
      h('div', { class: 'chat-card-body' },
        h('div', { class: 'chat-card-top' }, h('b', { text: meta.title || m.text || 'Task' }), h('span', { class: 'chip ' + cls, text: TASK_STATE_LABEL[state] || state || 'task' })),
        meta.note ? h('div', { class: 'chat-card-note', text: meta.note }) : null,
        h('div', { class: 'chat-card-meta', text: 'Task · ' + fmtClock(m.created) }),
      ),
    );
  }
  if (m.kind === 'workflow') {
    const wf = meta.workflow || {};
    const run = meta.run;
    if (run) {
      const st = String(run.status || '');
      const cls = st === 'ok' ? 'ok' : st === 'error' ? 'err' : st === 'stopped' ? 'warn' : 'accent';
      return h('div', { class: 'chat-card workflow' },
        h('div', { class: 'chat-card-ico' }, icon('clock')),
        h('div', { class: 'chat-card-body' },
          h('div', { class: 'chat-card-top' }, h('b', { text: 'Workflow: ' + (wf.name || m.text || 'Workflow') }), h('span', { class: 'chip ' + cls, text: RUN_STATE_LABEL[st] || st })),
          wf.schedule_text ? h('div', { class: 'chat-card-note', text: wf.schedule_text + (run.trigger === 'manual' ? ' · run now' : run.trigger === 'catch-up' ? ' · caught up' : '') }) : null,
          run.error ? h('div', { class: 'chat-card-note err', text: run.error }) : (run.detail ? h('div', { class: 'chat-card-note', text: run.detail }) : null),
          h('div', { class: 'chat-card-meta', text: 'Workflow run · ' + fmtWhen(run.finished || run.started) }),
        ),
      );
    }
    return h('div', { class: 'chat-card workflow' },
      h('div', { class: 'chat-card-ico' }, icon('clock')),
      h('div', { class: 'chat-card-body' },
        h('div', { class: 'chat-card-top' }, h('b', { text: 'Workflow created: ' + (wf.name || m.text || 'Workflow') }), h('span', { class: 'chip ok', text: 'scheduled' })),
        h('div', { class: 'chat-card-note', text: (wf.schedule_text || '') + (wf.prompt ? ' — ' + wf.prompt : '') }),
        h('div', { class: 'chat-card-meta', text: 'Workflows · ' + fmtClock(m.created) }),
      ),
    );
  }
  if (m.kind === 'error' || m.role === 'system') {
    return h('div', { class: 'chat-msg system error' },
      h('div', { class: 'chat-avatar' }, icon('alert')),
      h('div', { class: 'chat-bubble' }, h('div', { class: 'chat-text', text: m.text }), h('div', { class: 'chat-meta', text: 'Opendive · ' + fmtClock(m.created) })),
    );
  }
  const mine = m.role === 'user';
  return h('div', { class: 'chat-msg ' + (mine ? 'user' : 'assistant') },
    h('div', { class: 'chat-avatar' }, icon(mine ? 'user' : 'bot')),
    h('div', { class: 'chat-bubble' },
      h('div', { class: 'chat-text', text: m.text }),
      h('div', { class: 'chat-meta' }, (mine ? 'You' : 'Opendive') + (m.kind === 'voice' ? ' · voice' : '') + ' · ' + fmtClock(m.created)),
    ),
  );
}
function chatDraftEl(d) {
  const sched = d.schedule || {};
  return h('div', { class: 'chat-card draft' },
    h('div', { class: 'chat-card-ico' }, icon('clock')),
    h('div', { class: 'chat-card-body' },
      h('div', { class: 'chat-card-top' }, h('b', { text: 'Create this workflow?' }), h('span', { class: 'chip accent', text: 'needs confirmation' })),
      h('div', { class: 'chat-card-note' }, h('b', { text: d.name }), ' — ' + describeScheduleJs(sched)),
      h('div', { class: 'chat-card-note', text: 'Task: ' + d.prompt }),
      h('div', { class: 'chat-card-actions' },
        h('button', { class: 'btn sm primary', onclick: confirmDraft }, icon('check'), 'Create workflow'),
        h('button', { class: 'btn sm', onclick: editDraft }, icon('edit'), 'Edit'),
        h('button', { class: 'btn sm ghost', onclick: () => { S.chatDraft = null; renderChat(); } }, 'Dismiss'),
      ),
    ),
  );
}
function renderChat() {
  const list = $('#chatList');
  if (!list) return;
  const sc = $('#chatScroll');
  const near = sc ? (sc.scrollHeight - sc.scrollTop - sc.clientHeight < 180) : true;
  list.replaceChildren();
  const msgs = S.chat || [];
  const empty = $('#chatEmpty');
  if (empty) empty.style.display = (msgs.length || S.chatDraft) ? 'none' : '';
  for (const m of msgs) list.append(chatMessageEl(m));
  if (S.chatDraft) list.append(chatDraftEl(S.chatDraft));
  if (sc && (near || S._chatForceScroll)) { sc.scrollTop = sc.scrollHeight; S._chatForceScroll = false; }
}
async function chatSend() {
  const input = $('#chatInput');
  const text = input.value.trim();
  if (!text) return;
  try {
    const r = await apiPost('/api/chat/send', { text });
    input.value = ''; autoGrow(input);
    if (r.workflow_draft) { S.chatDraft = r.workflow_draft; S._chatForceScroll = true; renderChat(); }
    if (!S.wsOpen) refreshState();
  } catch (e) { toast('error', e.message); }
}
async function confirmDraft() {
  const d = S.chatDraft;
  if (!d) return;
  try {
    const wf = Object.assign({ name: d.name, prompt: d.prompt }, d.schedule || {});
    const r = await apiPost('/api/workflows', { action: 'create', workflow: wf, from_chat: true });
    S.chatDraft = null;
    S.workflows = r.workflows || S.workflows;
    renderChat(); renderWorkflows();
    toast('ok', 'Workflow created: ' + ((r.workflow && r.workflow.name) || d.name));
  } catch (e) { toast('error', e.message); }
}
function editDraft() {
  const d = S.chatDraft;
  if (!d) return;
  S.chatDraft = null;
  renderChat();
  openWorkflowEditor({ name: d.name, prompt: d.prompt, schedule: d.schedule });
}

// ================================================================ Workflows
const TZ_OPTIONS = ['local', 'UTC', '-08:00', '-07:00', '-06:00', '-05:00', '-04:00', '-03:00', '+01:00', '+02:00', '+03:00', '+04:00', '+05:30', '+06:00', '+07:00', '+08:00', '+09:00', '+10:00', '+12:00'];
function toLocalInput(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  const p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}
function wfStatusChip(wf) {
  if (wf.last_status === 'running') return h('span', { class: 'chip accent' }, h('span', { class: 'dot' }), 'running');
  if (!wf.enabled) return h('span', { class: 'chip', text: 'paused' });
  if (wf.last_status === 'ok') return h('span', { class: 'chip ok', text: 'last run ok' });
  if (wf.last_status === 'error') return h('span', { class: 'chip err', text: 'last run failed' });
  if (wf.last_status === 'stopped') return h('span', { class: 'chip warn', text: 'last run stopped' });
  return h('span', { class: 'chip teal', text: 'scheduled' });
}
function workflowCard(wf) {
  const card = h('div', { class: 'card wf-card' + (wf.enabled ? '' : ' paused') });
  const head = h('div', { class: 'wf-head' },
    h('div', { class: 'wf-title-wrap' },
      h('div', { class: 'wf-name', text: wf.name }),
      h('div', { class: 'wf-schedule', text: wf.schedule_text || describeScheduleJs(wf.schedule) }),
    ),
    wfStatusChip(wf),
  );
  const prompt = h('div', { class: 'wf-prompt', text: wf.prompt });
  const facts = [];
  if (wf.enabled && wf.next_run) facts.push('Next run: ' + fmtWhen(wf.next_run));
  else if (!wf.enabled) facts.push('Paused — will not run on schedule');
  else facts.push('No next run');
  if (wf.last_run) facts.push('Last run: ' + fmtWhen(wf.last_run) + (wf.last_status ? ' (' + (RUN_STATE_LABEL[wf.last_status] || wf.last_status) + ')' : ''));
  facts.push(`Runs: ${wf.run_count || 0} · Failures: ${wf.fail_count || 0}`);
  const retryLabel = { none: 'no retry', retry_once: 'retry once', retry_twice: 'retry twice' }[wf.retry_policy] || wf.retry_policy;
  facts.push('Retry: ' + retryLabel + (wf.catch_up ? ' · catch up missed runs' : ' · skip missed runs'));
  if (wf.mode) facts.push('Mode: ' + wf.mode);
  const meta = h('div', { class: 'wf-facts' }, facts.map(t => h('span', { text: t })));
  const body = h('div', { class: 'wf-body' }, prompt, meta);
  if (wf.last_error) body.append(h('div', { class: 'wf-error' }, icon('alert'), h('span', { text: wf.last_error })));
  const actions = h('div', { class: 'wf-actions' },
    h('button', { class: 'btn sm', title: 'Run this workflow now', onclick: () => workflowAction('run', wf.id) }, icon('play'), 'Run now'),
    h('button', { class: 'btn sm', onclick: () => workflowAction(wf.enabled ? 'pause' : 'resume', wf.id) }, icon(wf.enabled ? 'pause' : 'play'), wf.enabled ? 'Pause' : 'Resume'),
    h('button', { class: 'btn sm', onclick: () => openWorkflowEditor(wf) }, icon('edit'), 'Edit'),
    h('button', { class: 'btn sm ghost', title: 'Delete this workflow and its history', onclick: async () => {
      const ok = await dialog({ title: 'Delete workflow?', text: `“${wf.name}” and its run history will be removed. This cannot be undone.`, okText: 'Delete', danger: true, icon: 'trash' });
      if (ok) workflowAction('delete', wf.id);
    } }, icon('trash'), 'Delete'),
  );
  card.append(head, body, actions);
  return card;
}
function renderWorkflows() {
  const list = $('#wfList');
  if (!list) return;
  const wfs = S.workflows || [];
  list.replaceChildren();
  if (!wfs.length) {
    list.append(h('div', { class: 'wf-empty' },
      h('b', { text: 'No workflows yet' }),
      h('span', { text: 'Create one here, or type a schedule in Chat such as “Every day at 9:00 check my inbox” and confirm it.' }),
      h('button', { class: 'btn sm primary', onclick: () => openWorkflowEditor(null) }, icon('plus'), 'New workflow'),
    ));
  } else {
    for (const wf of wfs) list.append(workflowCard(wf));
  }
  renderWorkflowRuns();
}
function renderWorkflowRuns() {
  const host = $('#wfRuns');
  if (!host) return;
  const runs = S.workflowRuns || [];
  const count = $('#wfRunCount');
  if (count) count.textContent = runs.length ? `${runs.length} shown` : 'none yet';
  host.replaceChildren();
  if (!runs.length) { host.append(h('div', { class: 'wf-run-empty', text: 'No runs yet. A run appears here when a workflow fires or you press Run now.' })); return; }
  const names = {};
  for (const wf of (S.workflows || [])) names[wf.id] = wf.name;
  for (const r of runs) {
    const st = String(r.status || '');
    const cls = st === 'ok' ? 'ok' : st === 'error' ? 'err' : st === 'stopped' ? 'warn' : 'accent';
    const row = h('div', { class: 'wf-run' },
      h('span', { class: 'wf-run-time', text: fmtWhen(r.started) }),
      h('span', { class: 'wf-run-name', text: names[r.workflow_id] || ('Workflow #' + r.workflow_id) }),
      h('span', { class: 'chip ' + cls, text: RUN_STATE_LABEL[st] || st }),
      h('span', { class: 'wf-run-trigger', text: r.trigger === 'manual' ? 'run now' : r.trigger === 'catch-up' ? 'caught up' : 'scheduled' }),
      h('span', { class: 'wf-run-detail', text: r.error || r.detail || '' }),
    );
    host.append(row);
  }
}
async function workflowAction(action, id, extra) {
  try {
    const r = await apiPost('/api/workflows', Object.assign({ action, id }, extra || {}));
    if (r.workflows) S.workflows = r.workflows;
    if (action === 'run') toast('ok', 'Workflow started. Watch Chat for the result.');
    if (action === 'delete') toast('ok', 'Workflow deleted.');
    renderWorkflows();
  } catch (e) { toast('error', e.message); }
}
function openWorkflowEditor(wf) {
  const base = { name: '', prompt: '', schedule_kind: 'daily', interval_minutes: 30, time_of_day: '09:00', weekdays: [0, 1, 2, 3, 4], run_at: null, timezone: 'local', mode: '', retry_policy: 'none', catch_up: true, enabled: true };
  const edit = wf ? Object.assign({ id: wf.id, enabled: wf.enabled !== false, retry_policy: wf.retry_policy || 'none', catch_up: wf.catch_up !== false, mode: wf.mode || '' }, wf.schedule || {}) : base;
  if (edit.schedule_kind === 'once' && !edit.run_at) edit.run_at = Math.floor(Date.now() / 1000) + 3600;
  S.wfEdit = edit;
  $('#wfTitle').textContent = wf && wf.id ? 'Edit workflow' : 'New workflow';
  renderWorkflowForm();
  $('#wfLayer').classList.add('on');
}
function renderWorkflowForm() {
  const e = S.wfEdit;
  const host = $('#wfForm');
  if (!host || !e) return;
  host.replaceChildren();
  const field = (label, control, hint) => h('div', { class: 'wf-field' }, h('label', { text: label }), control, hint ? h('span', { class: 'hint', text: hint }) : null);
  const nameIn = h('input', { class: 'input full', type: 'text', value: e.name || '', placeholder: 'e.g. Morning inbox check', maxlength: '120' });
  nameIn.addEventListener('input', () => { e.name = nameIn.value; });
  const promptIn = h('textarea', { class: 'textarea full', rows: '3', placeholder: 'What should Opendive do each time? e.g. Open my mail app and summarize new messages.' });
  promptIn.value = e.prompt || '';
  promptIn.addEventListener('input', () => { e.prompt = promptIn.value; });
  host.append(field('Name', nameIn), field('Task for Opendive', promptIn));
  const kindSel = h('select', { class: 'select full' });
  for (const [v, l] of [['interval', 'Every few minutes or hours'], ['daily', 'Every day at a time'], ['weekly', 'On chosen weekdays at a time'], ['once', 'Once at a date and time']]) kindSel.append(h('option', { value: v, selected: e.schedule_kind === v, text: l }));
  kindSel.addEventListener('change', () => { e.schedule_kind = kindSel.value; renderWorkflowForm(); });
  host.append(field('Schedule', kindSel));
  if (e.schedule_kind === 'interval') {
    const n = h('input', { class: 'input num', type: 'number', min: '1', max: '10080', value: String(e.interval_minutes || 30) });
    n.addEventListener('input', () => { e.interval_minutes = parseInt(n.value, 10) || 0; });
    host.append(field('Every N minutes', h('div', { class: 'prov-row' }, n, h('span', { class: 'hint', text: '1 to 10080 minutes (one week). 60 = every hour.' }))));
  } else if (e.schedule_kind === 'daily' || e.schedule_kind === 'weekly') {
    const t = h('input', { class: 'input', type: 'time', value: e.time_of_day || '09:00' });
    t.addEventListener('input', () => { e.time_of_day = t.value || '09:00'; });
    host.append(field('Time of day', t));
    if (e.schedule_kind === 'weekly') {
      const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
      const row = h('div', { class: 'wf-days' });
      for (let i = 0; i < 7; i++) {
        const cb = h('input', { type: 'checkbox', checked: (e.weekdays || []).includes(i) });
        cb.addEventListener('change', () => {
          const set = new Set(e.weekdays || []);
          if (cb.checked) set.add(i); else set.delete(i);
          e.weekdays = Array.from(set).sort((a, b) => a - b);
        });
        row.append(h('label', { class: 'wf-day' }, cb, h('span', { text: days[i] })));
      }
      host.append(field('Weekdays', row));
    }
  } else if (e.schedule_kind === 'once') {
    const dt = h('input', { class: 'input', type: 'datetime-local', value: toLocalInput(e.run_at) });
    dt.addEventListener('input', () => { const ms = new Date(dt.value).getTime(); if (Number.isFinite(ms)) e.run_at = ms / 1000; });
    host.append(field('Date and time', dt));
  }
  const tzSel = h('select', { class: 'select full' });
  for (const tz of TZ_OPTIONS) tzSel.append(h('option', { value: tz, selected: (e.timezone || 'local') === tz, text: tz === 'local' ? 'This PC\'s local time (follows daylight saving)' : (tz === 'UTC' ? 'UTC' : 'UTC' + tz) }));
  tzSel.addEventListener('change', () => { e.timezone = tzSel.value; });
  host.append(field('Timezone', tzSel));
  const modeSel = h('select', { class: 'select full' });
  for (const [v, l] of [['', 'Use the app\'s current mode'], ['dry-run', 'Dry run — plan only'], ['guide', 'Guide — watch and explain'], ['drive', 'Drive — real control (needs permission)']]) modeSel.append(h('option', { value: v, selected: (e.mode || '') === v, text: l }));
  modeSel.addEventListener('change', () => { e.mode = modeSel.value; });
  const retrySel = h('select', { class: 'select full' });
  for (const [v, l] of [['none', 'No retry'], ['retry_once', 'Retry once after 1 minute'], ['retry_twice', 'Retry up to two times']]) retrySel.append(h('option', { value: v, selected: (e.retry_policy || 'none') === v, text: l }));
  retrySel.addEventListener('change', () => { e.retry_policy = retrySel.value; });
  host.append(h('div', { class: 'wf-two' }, field('Mode', modeSel), field('On failure', retrySel)));
  const catchCb = h('input', { type: 'checkbox', checked: e.catch_up !== false });
  catchCb.addEventListener('change', () => { e.catch_up = catchCb.checked; });
  const enCb = h('input', { type: 'checkbox', checked: e.enabled !== false });
  enCb.addEventListener('change', () => { e.enabled = enCb.checked; });
  host.append(h('div', { class: 'wf-checks' },
    h('label', { class: 'wf-check' }, catchCb, h('span', { text: 'Catch up a missed run once when Opendive starts again' })),
    h('label', { class: 'wf-check' }, enCb, h('span', { text: 'Enabled (runs on schedule)' })),
  ));
}
async function saveWorkflowForm() {
  const e = S.wfEdit;
  if (!e) return;
  const name = (e.name || '').trim();
  const prompt = (e.prompt || '').trim();
  if (!name) { toast('warn', 'Give the workflow a name.'); return; }
  if (!prompt) { toast('warn', 'Describe the task Opendive should do.'); return; }
  const wf = { name, prompt, schedule_kind: e.schedule_kind, timezone: e.timezone || 'local', mode: e.mode || '', retry_policy: e.retry_policy || 'none', catch_up: e.catch_up !== false, enabled: e.enabled !== false };
  if (e.schedule_kind === 'interval') {
    wf.interval_minutes = Number(e.interval_minutes) || 0;
    if (wf.interval_minutes < 1) { toast('warn', 'Interval must be at least 1 minute.'); return; }
  } else if (e.schedule_kind === 'daily' || e.schedule_kind === 'weekly') {
    wf.time_of_day = e.time_of_day || '09:00';
    if (e.schedule_kind === 'weekly') {
      wf.weekdays = e.weekdays || [];
      if (!wf.weekdays.length) { toast('warn', 'Pick at least one weekday.'); return; }
    }
  } else if (e.schedule_kind === 'once') {
    if (!e.run_at || e.run_at * 1000 <= Date.now()) { toast('warn', 'Pick a date and time in the future.'); return; }
    wf.run_at = e.run_at;
  }
  try {
    const payload = e.id ? { action: 'update', id: e.id, workflow: wf } : { action: 'create', workflow: wf };
    const r = await apiPost('/api/workflows', payload);
    S.workflows = r.workflows || S.workflows;
    $('#wfLayer').classList.remove('on');
    S.wfEdit = null;
    toast('ok', e.id ? 'Workflow updated.' : 'Workflow created.');
    renderWorkflows();
  } catch (err) { toast('error', err.message); }
}

// ====================================================================== MCP
function copyText(text, label) {
  const done = () => toast('ok', (label || 'Copied') + ' copied to the clipboard.', { timeout: 1800 });
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(done).catch(() => fallback());
  } else fallback();
  function fallback() {
    try {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.append(ta); ta.select(); document.execCommand('copy'); ta.remove(); done();
    } catch (e) { toast('error', 'Could not copy. Select the text and copy it manually.'); }
  }
}
function permSummary(p) {
  if (!p) return 'No access';
  if (p.allow_drive && p.allow_act && p.allow_run_task) return 'Full control';
  if (p.allow_run_task) return 'Tasks only';
  return 'Read only';
}
function permPreset(p) {
  if (!p) return 'read';
  if (p.allow_drive && p.allow_act && p.allow_run_task && p.allow_point && p.allow_set_mode) return 'control';
  if (p.allow_run_task && !p.allow_act && !p.allow_point && !p.allow_drive) return 'tasks';
  if (!p.allow_run_task && !p.allow_act && !p.allow_point && !p.allow_drive) return 'read';
  return 'custom';
}
async function mcpAction(action, extra) {
  try {
    const r = await apiPost('/api/mcp', Object.assign({ action }, extra || {}));
    if (r.mcp) S.mcp = r.mcp;
    if (r.token) S.mcpToken = { name: (r.client && r.client.name) || 'Client', token: r.token };
    renderMcp();
    return r;
  } catch (e) { toast('error', e.message); return null; }
}
function renderMcp() {
  const host = $('#mcpContent');
  if (!host) return;
  const m = S.mcp;
  const chip = $('#mcpStatusChip');
  if (!m) {
    if (chip) { chip.className = 'chip'; chip.textContent = 'Unavailable'; }
    host.replaceChildren(noteBox('The MCP server is not available in this session.', 'err', 'alert'));
    return;
  }
  const cfg = m.config || {};
  if (chip) {
    chip.className = 'chip ' + (m.running ? 'ok' : (cfg.enabled ? 'warn' : ''));
    chip.textContent = m.running ? 'Running · 127.0.0.1:' + m.port : (cfg.enabled ? 'Stopped' : 'Off');
  }
  const wrap = h('div', { class: 'set-section mcp-wrap' });
  wrap.append(noteBox('The MCP server listens on 127.0.0.1 only. Every request needs a client token; tokens are stored hashed and shown once when created. Each client has its own tool permissions, and every tool call is written to the audit log. Sensitive actions still ask for your approval in the app.', '', 'shield'));

  // Server
  const portIn = h('input', { class: 'input num', type: 'number', min: '1024', max: '65535', value: String(cfg.port || 8766) });
  const portBtn = h('button', { class: 'btn sm', onclick: () => mcpAction('set_config', { port: parseInt(portIn.value, 10) }) }, 'Apply port');
  const mcpToggle = (title, desc, checked, onchange) => {
    const input = h('input', { type: 'checkbox', checked: !!checked, onchange: async (e) => { const r = await mcpAction('set_config', onchange(e.target.checked)); if (!r) e.target.checked = !e.target.checked; } });
    return setRow(title, desc, h('label', { class: 'toggle' }, input, h('span')));
  };
  const rows = [
    mcpToggle('Enable the MCP server', 'Runs a hidden local MCP server as a child process while Opendive is open.', cfg.enabled, (checked) => ({ enabled: checked })),
    mcpToggle('Local HTTP endpoint', 'Streamable HTTP on 127.0.0.1 for apps that connect over HTTP. Off means only the stdio config below is available.', cfg.http_enabled, (checked) => ({ http_enabled: checked })),
    setRow('Port', 'Loopback port for the HTTP endpoint. If it is busy, Opendive picks a free port and shows it here.', h('div', { class: 'prov-row' }, portIn, portBtn)),
    setRow('Status', 'Live state of the MCP child process.', h('span', { class: 'chip ' + (m.running ? 'ok' : 'warn'), text: m.running ? 'Running (pid ' + m.pid + ')' : (m.error || 'Stopped') })),
    setRow('HTTP endpoint', 'Give this URL and a client token to an MCP client that supports Streamable HTTP.', h('div', { class: 'set-control wrap' }, h('span', { class: 'mono-text', text: m.endpoint || 'Not running' }), m.endpoint ? h('button', { class: 'btn sm', onclick: () => copyText(m.endpoint, 'Endpoint') }, 'Copy') : null), { stack: true }),
    setRow('Brain port', 'The MCP server talks to the running Opendive brain on this loopback port. It restarts when the brain restarts.', h('span', { class: 'mono-text', text: m.brain_port ? String(m.brain_port) : 'Not connected yet' })),
  ];
  if (m.error) rows.push(setRow('Last error', 'Details are in the MCP log file.', h('span', { class: 'prov-detail err', text: m.error })));
  wrap.append(group('Server', rows));

  // New client
  const nameIn = h('input', { class: 'input', type: 'text', placeholder: 'Client name, e.g. Claude Desktop', value: S.mcpNew.name || '', maxlength: '80' });
  nameIn.addEventListener('input', () => { S.mcpNew.name = nameIn.value; });
  const presetSel = h('select', { class: 'select' });
  const presets = m.presets || {};
  for (const key of ['read', 'tasks', 'control']) {
    if (!presets[key]) continue;
    presetSel.append(h('option', { value: key, selected: S.mcpNew.preset === key, text: presets[key].label }));
  }
  presetSel.addEventListener('change', () => { S.mcpNew.preset = presetSel.value; });
  const createBtn = h('button', { class: 'btn sm primary', onclick: async () => {
    const name = (S.mcpNew.name || '').trim();
    if (!name) { toast('warn', 'Enter a name for the client.'); nameIn.focus(); return; }
    const r = await mcpAction('create_client', { name, preset: S.mcpNew.preset || 'read' });
    if (r) { S.mcpNew.name = ''; toast('ok', 'Client created. Copy its token now — it is shown only once.'); }
  } }, icon('plus'), 'Create client');
  wrap.append(group('Add a client',
    setRow('Client name and access', 'Read only: observe and list tasks. Tasks: start tasks in dry run. Full control: real actions, still with safety checks and approvals.', h('div', { class: 'prov-row' }, nameIn, presetSel, createBtn), { stack: true }),
  ));

  if (S.mcpToken) {
    const t = S.mcpToken;
    wrap.append(group('New token — copy it now',
      setRow('Token for ' + t.name, 'This token is shown once. Opendive stores only a hash of it. If you lose it, rotate the token.', h('div', { class: 'prov-row' }, h('span', { class: 'mono-text', text: t.token }), h('button', { class: 'btn sm', onclick: () => copyText(t.token, 'Token') }, 'Copy'), h('button', { class: 'btn sm ghost', onclick: () => { S.mcpToken = null; renderMcp(); } }, 'Hide')), { stack: true }),
    ));
  }

  // Clients
  const clientRows = [];
  for (const c of (m.clients || [])) {
    const perms = c.permissions || {};
    const preset = permPreset(perms);
    const editing = S.mcpEdit && S.mcpEdit.id === c.id;
    const head = h('div', { class: 'mcp-client-head' },
      h('div', null,
        h('div', { class: 'mcp-client-name' }, c.name, c.kind === 'stdio' ? h('span', { class: 'chip', text: 'local stdio' }) : null, c.revoked ? h('span', { class: 'chip err', text: 'revoked' }) : h('span', { class: 'chip ok', text: 'active' })),
        h('div', { class: 'mcp-client-meta', text: `Token ${c.token_prefix || '—'} · ${permSummary(perms)} · ${c.request_count || 0} calls · last used ${c.last_seen ? fmtWhen(c.last_seen) : 'never'}` }),
      ),
    );
    const sel = h('select', { class: 'select' });
    for (const key of ['read', 'tasks', 'control', 'custom']) {
      const label = key === 'custom' ? 'Custom permissions…' : ((presets[key] && presets[key].label) || key);
      sel.append(h('option', { value: key, selected: preset === key, text: label }));
    }
    sel.addEventListener('change', () => {
      if (sel.value === 'custom') { S.mcpEdit = { id: c.id, permissions: JSON.parse(JSON.stringify(perms)) }; renderMcp(); }
      else { S.mcpEdit = null; mcpAction('update_client', { id: c.id, permissions: (presets[sel.value] || {}).permissions || {} }); }
    });
    const actions = h('div', { class: 'prov-row' }, sel,
      (c.revoked || c.kind === 'stdio') ? null : h('button', { class: 'btn sm', title: 'Revoke this token now', onclick: () => mcpAction('revoke', { id: c.id }) }, 'Revoke'),
      h('button', { class: 'btn sm', title: 'Create a new token and invalidate the old one', onclick: async () => { const r = await mcpAction('rotate', { id: c.id }); if (r) toast('ok', 'New token created. Copy it now — it is shown only once.'); } }, 'Rotate token'),
      c.kind === 'stdio' ? null : h('button', { class: 'btn sm ghost', onclick: async () => { const ok = await dialog({ title: 'Delete client?', text: `“${c.name}” will lose access immediately.`, okText: 'Delete', danger: true, icon: 'trash' }); if (ok) mcpAction('delete_client', { id: c.id }); } }, icon('trash'), 'Delete'),
    );
    const block = h('div', { class: 'mcp-client' + (c.revoked ? ' revoked' : '') }, head, actions);
    if (editing) {
      const p = S.mcpEdit.permissions;
      const checks = [];
      for (const [key, label] of [['allow_run_task', 'Start tasks (run_task)'], ['allow_act', 'Run command lines (act)'], ['allow_point', 'Pointer steps (point)'], ['allow_set_mode', 'Change mode (set_mode)'], ['allow_drive', 'Allow Drive mode (real input)'], ['allow_background', 'Allow Background mode'], ['allow_stop', 'Allow Stop']]) {
        const cb = h('input', { type: 'checkbox', checked: !!p[key] });
        cb.addEventListener('change', () => { p[key] = cb.checked; });
        checks.push(h('label', { class: 'wf-check' }, cb, h('span', { text: label })));
      }
      const modeSel = h('select', { class: 'select' });
      for (const mo of ['dry-run', 'guide', 'drive', 'background']) modeSel.append(h('option', { value: mo, selected: p.max_mode === mo, text: 'Max mode: ' + mo }));
      modeSel.addEventListener('change', () => { p.max_mode = modeSel.value; });
      const save = h('button', { class: 'btn sm primary', onclick: async () => { const r = await mcpAction('update_client', { id: c.id, permissions: p }); if (r) { S.mcpEdit = null; renderMcp(); toast('ok', 'Permissions saved.'); } } }, 'Save permissions');
      const cancel = h('button', { class: 'btn sm ghost', onclick: () => { S.mcpEdit = null; renderMcp(); } }, 'Cancel');
      block.append(h('div', { class: 'mcp-custom' }, h('div', { class: 'wf-checks' }, checks), h('div', { class: 'prov-row' }, modeSel, save, cancel)));
    }
    clientRows.push(block);
  }
  if (!clientRows.length) clientRows.push(h('div', { class: 'wf-run-empty', text: 'No clients yet.' }));
  wrap.append(group('Clients and permissions', clientRows));

  // Stdio config
  const stdioText = JSON.stringify((m.stdio || {}).mcpServers || {}, null, 2);
  wrap.append(group('Local stdio client (Claude Desktop, Cursor, other stdio clients)',
    setRow('Configuration', 'Paste this into the MCP servers configuration of a stdio client. It starts its own local Opendive MCP process with the local stdio token. The app must be open for tasks to run.', h('div', { class: 'set-control wrap' }, h('button', { class: 'btn sm', onclick: () => copyText(stdioText, 'Configuration') }, 'Copy JSON')), { stack: false }),
    h('div', { class: 'mcp-stdio' }, h('pre', { class: 'log-pre', text: stdioText })),
  ));

  // Audit log
  const auditRows = [];
  for (const a of (m.audit || [])) {
    auditRows.push(h('div', { class: 'mcp-audit-row' },
      h('span', { class: 'mcp-audit-time', text: fmtWhen(a.time) }),
      h('span', { class: 'mcp-audit-client', text: a.client || '—' }),
      h('span', { class: 'mcp-audit-tool', text: a.tool || '' }),
      h('span', { class: 'chip ' + (a.ok ? 'ok' : 'err'), text: a.ok ? 'allowed' : 'denied' }),
      h('span', { class: 'mcp-audit-detail', text: (a.error || a.args || '') + (a.ms ? ' · ' + a.ms + ' ms' : '') }),
    ));
  }
  if (!auditRows.length) auditRows.push(h('div', { class: 'wf-run-empty', text: 'No tool calls yet. Every MCP tool call appears here.' }));
  wrap.append(group('Audit log', auditRows));
  host.replaceChildren(wrap);
}

// ------------------------------------------------------------------- actions
function triggerTalkShortcut() {
  if (S.ptt) pttStop(); else pttStart();
}

// -------------------------------------------------------------------- wiring
function wire() {
  $$('.nav-item').forEach(b => b.addEventListener('click', () => switchView(b.dataset.view)));
  $$('#modeSeg button').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));

  $('#overlayToggle').addEventListener('click', async () => {
    try { await saveSettings({ overlay: !S.settings.overlay }); } catch (e) {}
  });

  const prompt = $('#promptInput');
  prompt.addEventListener('input', () => autoGrow(prompt));
  prompt.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submitPrompt(); }
  });
  $('#sendIconBtn').addEventListener('click', submitPrompt);

  const micBtn = $('#micBtn');
  micBtn.addEventListener('pointerdown', (e) => { e.preventDefault(); if (S.mic.mode === 'live') return; pttStart(); try { micBtn.setPointerCapture(e.pointerId); } catch (err) {} });
  micBtn.addEventListener('pointerup', (e) => { e.preventDefault(); pttStop(); });
  micBtn.addEventListener('pointercancel', () => pttStop());
  micBtn.addEventListener('contextmenu', (e) => e.preventDefault());
  micBtn.addEventListener('keydown', (e) => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); pttStart(); } });
  micBtn.addEventListener('keyup', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); pttStop(); } });

  $('#liveBtn').addEventListener('click', toggleLive);
  $('#stopBtn').addEventListener('click', () => {
    if (!send({ type: 'stop' })) apiPost('/api/stop').catch(e => toast('error', e.message));
  });

  $('#confirmApprove').addEventListener('click', () => answerConfirm(true));
  $('#confirmDeny').addEventListener('click', () => answerConfirm(false));

  // Chat view
  const chatInput = $('#chatInput');
  chatInput.addEventListener('input', () => autoGrow(chatInput));
  chatInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); chatSend(); }
  });
  $('#chatSendBtn').addEventListener('click', chatSend);
  $('#chatStopBtn').addEventListener('click', () => { if (!send({ type: 'stop' })) apiPost('/api/stop').catch(e => toast('error', e.message)); });
  $('#chatLiveBtn').addEventListener('click', toggleLive);
  const chatMic = $('#chatMicBtn');
  chatMic.addEventListener('pointerdown', (e) => { e.preventDefault(); if (S.mic.mode === 'live') return; pttStart(); try { chatMic.setPointerCapture(e.pointerId); } catch (err) {} });
  chatMic.addEventListener('pointerup', (e) => { e.preventDefault(); pttStop(); });
  chatMic.addEventListener('pointercancel', () => pttStop());
  chatMic.addEventListener('contextmenu', (e) => e.preventDefault());
  chatMic.addEventListener('keydown', (e) => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); pttStart(); } });
  chatMic.addEventListener('keyup', (e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); pttStop(); } });
  $('#chatClearBtn').addEventListener('click', async () => {
    const ok = await dialog({ title: 'Clear chat history?', text: 'All chat messages, task cards and workflow cards are removed from this PC. Workflows themselves are kept.', okText: 'Clear chat', danger: true, icon: 'trash' });
    if (!ok) return;
    try { await apiPost('/api/chat/clear'); S.chat = []; S.chatDraft = null; renderChat(); toast('ok', 'Chat cleared.'); } catch (e) { toast('error', e.message); }
  });
  $$('#chatSuggest button').forEach(b => b.addEventListener('click', () => { chatInput.value = b.dataset.text || ''; autoGrow(chatInput); chatInput.focus(); }));

  // Workflows view
  $('#wfNewBtn').addEventListener('click', () => openWorkflowEditor(null));
  $('#wfCancel').addEventListener('click', () => { $('#wfLayer').classList.remove('on'); S.wfEdit = null; });
  $('#wfSave').addEventListener('click', saveWorkflowForm);
  $('#wfLayer').addEventListener('click', (e) => { if (e.target === $('#wfLayer')) { $('#wfLayer').classList.remove('on'); S.wfEdit = null; } });

  document.addEventListener('keydown', (e) => {
    if (S.confirm) {
      if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); answerConfirm(true); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); answerConfirm(false); }
      return;
    }
    if (e.key === 'Escape' && $('#wfLayer').classList.contains('on')) { $('#wfLayer').classList.remove('on'); S.wfEdit = null; return; }
    if (e.key === 'Escape' && S.recordingShortcut) { S.recordingShortcut = null; renderSettings(); }
  }, true);

  if ('speechSynthesis' in window) {
    loadVoices();
    speechSynthesis.addEventListener('voiceschanged', () => { loadVoices(); if (S.view === 'settings' && S.tab === 'voice' && !isEditingSettings()) renderSettings(); });
  }
  document.addEventListener('pointerdown', () => {
    try { const ctx = ensurePlayCtx(); if (ctx.state === 'suspended') ctx.resume().catch(() => {}); } catch (e) {}
  });
  window.addEventListener('beforeunload', () => { try { releaseMic(); if (S.ws) { S.ws.onclose = null; S.ws.close(); } } catch (e) {} });
}

// ---------------------------------------------------------------------- boot
async function boot() {
  wire();
  renderModeUI();
  $('#verTag').textContent = 'v1.1.0';
  try {
    const snap = await apiGet('/api/state');
    applySnapshot(snap);
  } catch (err) {
    toast('error', 'Could not load state: ' + err.message);
  }
  connectWS();
}

boot();
})();
