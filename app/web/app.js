import { nearestPlace } from './map.js';
import { state, canEdit, followViewer } from './live.js';
import { authScreen, shell, records, familyList, accountList, playerDialog, encounterDialog, reviewPanel } from './views.js';

const root = document.getElementById('app');
const activeUrl = () => '/api/runs/'+state.run.id;
const rememberedKey = () => 'soul-link-run.'+state.meta.account_id;
const runSummary = r => ({id:r.id,name:r.name,phase:r.phase,slots:r.slots,
  player_count:r.players.length,updated_at:r.updated_at,revision:r.revision});
let cycle = 0;
let editSnapshot = '';
let preview = null;
let pollTimer;
let requestVersion = 0;

async function api(path, method = 'GET', body, zip = false) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), method === 'GET' ? 5000 : 15000);
  try {
    const response = await fetch(path, { method, signal: controller.signal, credentials:'same-origin', cache:'no-store',
      headers: body ? {'Content-Type':'application/json'} : {}, body: body ? JSON.stringify(body) : undefined });
    if (response.ok && zip) return await response.blob();
    const data = await response.json();
    if (!response.ok) {
      const error = new Error(typeof data.detail === 'string' ? data.detail : 'Bitte prüfe deine Eingaben.');
      error.status = response.status;
      throw error;
    }
    return data;
  } catch (error) {
    if (error.name === 'AbortError' || error instanceof TypeError || error instanceof SyntaxError)
      throw new Error('Der Tracker ist nicht erreichbar. Prüfe den Server und die Verbindung.');
    throw error;
  } finally { clearTimeout(timeout); }
}

function showFeedback(message, error = false) {
  const dialogError = root.querySelector('dialog[open] .dialog-error');
  if (dialogError && error) { dialogError.textContent = message; return; }
  state.message = message; state.error = error;
  const area = root.querySelector('[data-feedback]');
  if (area) {
    area.hidden = !message; area.textContent = message;
    area.className = 'feedback'+(error ? ' error' : '');
    area.setAttribute('role', error ? 'alert' : 'status');
    if (error) area.scrollIntoView({block:'nearest'});
  }
}

function setBusy(busy) {
  state.busy = busy;
  root.setAttribute('aria-busy',String(busy));
  root.classList.toggle('saving',busy);
  root.querySelectorAll('button,input,select').forEach(control => {
    if (busy) { control.dataset.wasDisabled = String(control.disabled); control.disabled = true; }
    else if (control.dataset.wasDisabled !== undefined) {
      control.disabled = control.dataset.wasDisabled === 'true'; delete control.dataset.wasDisabled;
    }
  });
}

async function task(fn) {
  if (state.busy) return false;
  requestVersion++;
  setBusy(true);
  try {
    await fn();
    return true;
  } catch (error) {
    if (error.status === 401 && isSignedIn()) await init('Sitzung abgelaufen. Bitte erneut anmelden.');
    else showFeedback(error.message,true);
    return false;
  } finally { setBusy(false); }
}

function setRun(run, reset=false) {
  state.run = run;
  if (reset) {
    state.follow = true; state.recordSearch = ''; state.lockSearch = '';
    state.historyLimit = state.recordLimit = 30;
  }
  followViewer();
  try { localStorage.setItem(rememberedKey(),run.id); } catch {}
}

async function mutation(path, method, payload, message, nextPage) {
  return task(async () => {
    const run = await api(path,method,payload);
    setRun(run,run.id !== state.run?.id);
    state.runs = [runSummary(run), ...state.runs.filter(item => item.id !== run.id)];
    state.message = message; state.error = false;
    root.querySelector('dialog')?.close();
    if (nextPage) navigate(nextPage,true);
    else render();
  });
}

function isSignedIn() {
  return ['host','guest'].includes(state.meta?.viewer) && !state.joinCode;
}

function render(preserve = false) {
  if (!isSignedIn()) {
    document.title = 'Soul Link Tracker';
    root.innerHTML = authScreen();
    return;
  }
  if (!root.querySelector('.app-shell')) {
    root.innerHTML = '<div class="offline" role="alert" hidden>Verbindung unterbrochen · Stand veraltet. Erst nach der Synchronisierung weiterspielen.</div><div class="app-shell"></div>';
  }
  const main = root.querySelector('.app-shell');
  const forms = preserve ? [...main.querySelectorAll('form')] : [];
  const previous = document.activeElement;
  const focused = main.contains(previous) ? previous : null;
  const selection = focused?.matches('input[type="search"],input[type="text"],input:not([type])') ?
    [focused.selectionStart,focused.selectionEnd] : null;
  // Modals are siblings of the shell. A live update can't erase in-progress corrections.
  main.innerHTML = shell();
  for (const old of forms) {
    const form = main.querySelector(`[data-form="${old.dataset.form}"]`);
    if (!form) continue;
    for (const field of old.elements) {
      const fresh = field.name && form.elements.namedItem(field.name);
      if (!fresh || !field.dataset.dirty) continue;
      fresh.dataset.dirty = '1';
      if (field.type === 'checkbox') fresh.checked = field.checked;
      else fresh.value = field.value;
      if (field.name === 'account_id') showAccountChoice(fresh);
    }
  }
  if (preserve && focused) {
    // Keep repeated controls on the same account, device or player after a live update.
    const keys = ['control','search','action','id','player','account','place','method'].filter(k => focused.dataset[k]);
    const selector = keys.map(k => `[data-${k}="${CSS.escape(focused.dataset[k])}"]`).join('');
    const replacement = focused.name ? main.querySelector(`[name="${CSS.escape(focused.name)}"]`) :
      selector ? main.querySelector(selector) : null;
    replacement?.focus({preventScroll:true});
    if (selection) replacement?.setSelectionRange(...selection);
  }
  document.title = (state.run ? state.run.name+' · ' : '') + 'Soul Link Tracker';
}

function navigate(page, retainNotice = false) {
  state.page = page;
  if (page !== 'accounts') { state.invite = null; state.selectedAccount = null; state.accountSearch = ''; }
  if (!retainNotice) { state.message = ''; state.error = false; }
  render();
  root.querySelector('h1')?.focus({preventScroll:true});
  window.scrollTo(0,0);
}

function showDialog(html) {
  const dialog = document.createElement('dialog');
  dialog.className = 'dialog';
  dialog.innerHTML = html;
  dialog.setAttribute('aria-label',dialog.querySelector('h2').textContent);
  root.append(dialog);
  dialog.addEventListener('close', () => dialog.remove());
  dialog.showModal();
}

function selectPlace(place, method) {
  state.place = place;
  if (method) state.method = method;
  if (state.method === 'starter' && place !== 'newbark') state.method = 'land';
  state.follow = false;
}

function showOnline(online) {
  state.offline = !online;
  const notice = root.querySelector('.offline');
  if (notice) notice.hidden = online;
  root.classList.toggle('stale',!online);
}

async function poll() {
  const version = requestVersion;
  const before = state.run;
  try {
    if (!isSignedIn() || state.busy) return;
    const metadata = (++cycle % 5 === 0 || !before);
    const checkAccounts = (metadata || !!state.invite) && ['lobby','accounts','admin'].includes(state.page);
    const checkAccess = metadata && state.page === 'accounts' && state.meta.viewer === 'host';
    const [run,runs,accounts,access] = await Promise.all([
      before && api(activeUrl()), metadata && api('/api/runs'),checkAccounts && api('/api/accounts'),checkAccess && api('/api/access-log')
    ]);
    if (version !== requestVersion || state.busy || state.run !== before) return;
    showOnline(true);
    let refresh = false;
    if (accounts && !accounts.some(a => a.id === state.meta.account_id)) return init();
    if (runs && JSON.stringify(runs) !== JSON.stringify(state.runs)) {
      state.runs = runs;
      refresh = true;
      if (!before && runs.length) {
        const first = await api('/api/runs/'+runs[0].id);
        if (version !== requestVersion || state.busy) return;
        setRun(first,true);
        if (state.page === 'dashboard' && first.phase === 'lobby') state.page = 'lobby';
      }
    }
    if (accounts && (JSON.stringify(accounts) !== JSON.stringify(state.accounts) ||
        (state.invite && !state.invite.expires))) {
      state.accounts = accounts;
      reconcileInvite();
      refresh = true;
    }
    if (access && JSON.stringify(access) !== JSON.stringify(state.accessLog)) {
      state.accessLog = access;
      refresh = true;
    }
    if (run) {
      const signature = r => JSON.stringify([r.revision,r.viewer_id,r.is_host,
        ...r.players.map(p => {
          const c = p.connection || {};
          return [c.state,c.message,c.place_id,c.online];
        })]);
      if (run.viewer_id !== before.viewer_id || run.is_host !== before.is_host) return init();
      if (signature(run) !== signature(before)) {
        const started = before.phase === 'lobby' && run.phase === 'active';
        setRun(run);
        if (started && state.page === 'lobby') {
          state.message = 'Der Run hat begonnen. Öffne jetzt das Lua-Skript für diesen Run.';
          state.error = false;
          state.page = 'dashboard';
        }
        refresh = true;
      }
    }
    if (refresh) render(true);
  } catch (error) {
    if (version !== requestVersion) return;
    if ([401,403,404].includes(error.status)) return init(error.status === 401 ?
      'Sitzung abgelaufen. Bitte erneut anmelden.' : 'Der Zugriff auf diesen Run hat sich geändert.');
    showOnline(false);
  } finally {
    if (isSignedIn()) schedulePoll();
  }
}

function schedulePoll() {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll,document.hidden ? 3000 : 900);
}

async function init(message = '') {
  clearTimeout(pollTimer);
  const version = ++requestVersion;
  state.run = null; state.runs = []; state.accounts = []; state.invite = null;
  state.accessLog = []; state.selectedAccount = null; state.accountSearch = ''; state.accessLimit = 12;
  state.offline = false; state.page = 'dashboard'; state.message = message; state.error = !!message;
  root.classList.remove('stale');
  root.querySelector('dialog')?.remove();
  try {
    const meta = await api('/api/meta');
    if (version !== requestVersion) return;
    state.meta = meta;
    if (isSignedIn()) {
      const [runs,accounts] = await Promise.all([api('/api/runs'),api('/api/accounts')]);
      if (version !== requestVersion) return;
      state.runs = runs;
      state.accounts = accounts;
      if (runs.length) {
        let preferred;
        try { preferred = localStorage.getItem(rememberedKey()); } catch {}
        const run = await api('/api/runs/'+(runs.find(r => r.id === preferred)?.id || runs[0].id));
        if (version !== requestVersion) return;
        setRun(run,true);
        state.page = run.phase === 'lobby' ? 'lobby' : 'dashboard';
      }
      schedulePoll();
    }
    render();
  } catch (error) {
    root.innerHTML = '<main class="main"><h1>Soul Link ist gerade nicht erreichbar.</h1><p role="alert"></p><button class="button" type="button" data-action="retry">Erneut versuchen</button></main>';
    root.querySelector('[role="alert"]').textContent = error.message;
  }
}


function reconcileInvite() {
  const invite = state.invite;
  if (!invite) return;
  const account = state.accounts.find(a => a.username === invite.username);
  // The server omits the expiry once a link has been used, revoked or has expired.
  const expires = account?.invite_expires_at;
  if (!expires || account.suspended || (invite.expires && invite.expires !== expires)) {
    state.invite = null;
    return;
  }
  invite.reset = account.active;
  invite.expires = expires;
}

async function inviteAccount(data,id) {
  await task(async () => {
    const issued = await api('/api/accounts'+(id ? '/'+id+'/invite' : ''),'POST',data);
    state.invite = {...issued, reset:!!state.accounts.find(a=>a.id===id)?.active};
    state.accountSearch = '';
    state.message = ''; state.error = false;
    try {
      state.accounts = await api('/api/accounts');
      reconcileInvite();
    } finally {
      // Keep the new one-time URL even if refreshing account metadata fails.
      render();
      root.querySelector('.invite')?.scrollIntoView({block:'center'});
    }
  });
}

function downloadPackage(id) {
  return task(async () => {
    const blob = await api(activeUrl()+'/players/'+id+'/package','POST',undefined,true);
    const anchor = document.createElement('a');
    anchor.download = 'SoulLink-Spieler.zip';
    anchor.href = URL.createObjectURL(blob);
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(anchor.href),60000);
    showFeedback(`ZIP vollständig entpacken und ${state.meta.native_client ? 'SoulLink.exe' : 'start_spieler.bat'} innerhalb von 15 Minuten starten.`);
  });
}

function openEncounter(player,id) {
  if (!canEdit()) return;
  const e = id && state.run.encounters.find(row => row.id === id);
  preview = null;
  editSnapshot = JSON.stringify(e);
  showDialog(encounterDialog(player,e));
}

root.addEventListener('click', async event => {
  if (state.busy) return;
  const svg = event.target.closest('.map-panel .region-map');
  if (svg) {
    const place = nearestPlace(svg,event.clientX,event.clientY,state.meta.places);
    if (place) { selectPlace(place.id); render(); }
    return;
  }
  const control = event.target.closest('[data-action]');
  if (!control || control.disabled) return;
  const {action,id,player,place,method} = control.dataset;
  if (['dashboard','lobby','admin','new','history','accounts','links'].includes(action)) {
    navigate(action);
    if (['accounts','lobby','admin'].includes(action)) {
      clearTimeout(pollTimer); cycle = 4;
      await poll();
    }
  } else if (action === 'back-edit') {
    leavePreview(control.closest('form'));
  } else if (['suspend','cancel-invite','logout-all'].includes(action)) {
    await changeAccess(action,id);
  } else if (['view-account','access-log'].includes(action)) {
    state.selectedAccount = id || null;
    navigate('accounts');
    clearTimeout(pollTimer); cycle = 4;
    await poll();
    const target = id ? root.querySelector(`[data-account="${CSS.escape(id)}"]`) : root.querySelector('.access-log');
    target?.focus({preventScroll:true}); target?.scrollIntoView({block:'center'});
  } else if (action === 'track-record') {
    state.recordSearch = control.dataset.searchId || '';
    navigate('history');
  } else if (action === 'refresh-access') {
    clearTimeout(pollTimer); cycle = 4;
    await poll();
  } else if (action === 'more-access') {
    state.accessLimit += 30; render(true);
  } else if (action === 'retry') await init();
  else if (action === 'close-dialog') root.querySelector('dialog')?.close();
  else if (action === 'cancel-join') { state.joinCode = ''; await init(); }
  else if (action === 'logout') {
    await task(async () => {
      await api('/api/logout','POST');
      await init();
    });
  } else if (action === 'copy' || action === 'copy-login') {
    const login = action === 'copy-login';
    const input = root.querySelector(login ? '[data-login-url]' : '[data-invite]');
    if (!input) return;
    input.focus(); input.select();
    try {
      await navigator.clipboard.writeText(login ? location.origin : input.value);
      showFeedback(login ? 'Anmeldeadresse kopiert.' : 'Privater Einmallink kopiert.');
    } catch { showFeedback('Die Adresse ist markiert. Zum Kopieren Strg+C drücken.'); }
  } else if (action === 'hide-invite') { state.invite = null; render(true); }
  else if (action === 'reinvite') {
    const account = state.accounts.find(a => a.id === id);
    if (!account) return;
    const purpose = account.active ? 'Link zum Zurücksetzen des Passworts' : 'Aktivierungslink';
    if (confirm(`${purpose} für ${account.username} erstellen? Ein früherer Einmallink wird ungültig. Für eine normale Anmeldung genügt die Anmeldeadresse.`)) await inviteAccount(undefined,id);
  } else if (action === 'revoke') {
    const account = state.accounts.find(a => a.devices.some(d=>d.id===id));
    const device = account?.devices.find(d => d.id === id);
    if (!device || !confirm(`Gerätezugang für ${account.username} auf „${device.name}“ widerrufen? Dieses Gerät muss anschließend neu gekoppelt werden.`)) return;
    await task(async () => {
      await api('/api/devices/'+id,'DELETE');
      state.accounts = state.accounts.map(a => ({...a, devices:a.devices.filter(d=>d.id!==id)}));
      render(true);
      showFeedback('Gerätezugang widerrufen.');
    });
  } else if (action === 'package') await downloadPackage(player);
  else if (action === 'start') {
    await mutation(activeUrl()+'/start','POST',undefined,'Run gestartet. Jetzt das Lua-Skript für diesen Run öffnen und die Verbindung prüfen.','dashboard');
  } else if (action === 'remove-player') {
    if (confirm('Diesen Spieler aus der Lobby entfernen? Das Konto bleibt erhalten.'))
      await mutation(activeUrl()+'/players/'+player,'DELETE',undefined,'Spieler aus der Lobby entfernt.');
  } else if (action === 'edit-player' || action === 'assign') showDialog(playerDialog(player,action === 'assign'));
  else if (action === 'view-place' || action === 'method') {
    selectPlace(place || state.place,method);
    state.page = 'dashboard';
    render();
    if (place) root.querySelector('#johto').scrollIntoView({block:'nearest'});
  } else if (action === 'more-log') { state.historyLimit += 30; render(); }
  else if (action === 'more-records') {
    state.recordLimit += 30;
    root.querySelector('[data-results="recordSearch"]').innerHTML = records();
  } else if (action === 'add-encounter') openEncounter(player);
  else if (action === 'edit-encounter') openEncounter(null,id);
});

function showAccountChoice(target) {
  const label = target.form.querySelector('.account-choice');
  const account = state.accounts.find(a => a.id === target.value);
  label.textContent = account ? 'Konto · '+account.username : '';
  label.hidden = !account;
}

root.addEventListener('change', async event => {
  if (state.busy) return;
  const target = event.target;
  const form = target.form;
  if (form) target.dataset.dirty = '1';
  if (form && target.name === 'account_id') showAccountChoice(target);
  if (target.dataset.control === 'place') {
    selectPlace(target.value); render();
    root.querySelector('[data-control="place"]').focus({preventScroll:true});
  } else if (target.dataset.control === 'follow') {
    state.follow = target.checked; followViewer(); render();
  } else if (target.dataset.control === 'run') {
    const success = await task(async () => {
      const run = await api('/api/runs/'+target.value);
      setRun(run,true);
      navigate(run.phase === 'lobby' ? 'lobby' : 'dashboard');
    });
    if (!success && state.run) target.value = state.run.id;
  } else if (target.dataset.control === 'ready') {
    const desired = target.checked;
    const success = await mutation(activeUrl()+'/players/'+target.dataset.player,'PATCH',{ready:desired},'Bereitschaft aktualisiert.');
    if (!success) target.checked = !desired;
  } else if (form?.dataset.form === 'player' && target.name === 'account_id') {
    const name = form.elements.namedItem('name');
    name.value = state.accounts.find(a => a.id === target.value)?.username || '';
    name.dataset.dirty = '1';
  } else if (form?.dataset.form === 'encounter') {
    const fields = form.elements;
    const starter = fields.method.value === 'starter';
    if (starter) { fields.place_id.value = 'newbark'; fields.status.value = 'caught'; }
    fields.place_id.disabled = fields.status.disabled = starter;
    if (fields.fainted) {
      fields.fainted.disabled = fields.status.value !== 'caught';
      if (fields.fainted.disabled) fields.fainted.checked = false;
      const evolution = form.querySelector('.evolution');
      evolution.disabled = evolution.hidden = fields.species_id.value !== '133' || fields.status.value !== 'caught';
      fields.evolved.disabled = form.querySelector('[data-evolution-time]').hidden = Number(fields.evolution_id.value) <= 133;
    }
  }
});

root.addEventListener('input', event => {
  const target = event.target;
  if (target.matches('input')) {
    target.dataset.dirty = '1'; target.setCustomValidity('');
    if (target.name === 'password') target.form.elements.repeat?.setCustomValidity('');
  }
  const key = target.dataset.search;
  if (!key) return;
  state[key] = target.value;
  state.recordLimit = 30;
  const result = {recordSearch:records, lockSearch:familyList, accountSearch:accountList};
  root.querySelector(`[data-results="${key}"]`).innerHTML = result[key]();
});

async function submitEncounter(form,data) {
  const id = form.dataset.id;
  if (!canEdit()) return showFeedback('Die Bearbeitung ist nicht mehr erlaubt.',true);
  const old = id && state.run.encounters.find(e => e.id === id);
  if (id && JSON.stringify(old) !== editSnapshot)
    return showFeedback('Inzwischen hat sich die Begegnung geändert. Bitte schließe die Korrektur und prüfe den aktuellen Stand.',true);
  data.species_id = Number(data.species_id);
  data.level = Number(data.level);
  data.started_ms = new Date(data.started).getTime();
  delete data.started;
  if (!data.pokemon_id.trim()) delete data.pokemon_id;
  if (data.method === 'starter') { data.place_id = 'newbark'; data.status = 'caught'; }
  const {method,place_id} = data;
  if (id) {
    if ('evolution_id' in data) {
      data.evolution_id = Number(data.evolution_id);
      const at = data.evolved && new Date(data.evolved).getTime();
      if (data.evolution_id === (old.evolution_override?.species_id || 0) &&
          (!at || at === old.evolution_override?.at_ms)) delete data.evolution_id;
      else if (at) data.evolution_ms = at;
    }
    delete data.evolved;
    data.void = !!data.void;
    data.fainted = !!data.fainted;
    if (!data.reason.trim()) delete data.reason;
    for (const key of Object.keys(data)) {
      const previous = key === 'void' ? !!old.void : key === 'fainted' ? !!old.fainted_ms : old[key];
      if (data[key] === previous) delete data[key];
    }
    if (!Object.keys(data).some(key=>key!=='reason')) return showFeedback('Keine Änderung ausgewählt.',true);
  }
  const path = activeUrl()+'/encounters'+(id ? '/'+id : '');
  if (!preview || preview.payload !== JSON.stringify(data)) {
    await task(async () => {
      const result = await api(path+'/preview','POST',data);
      preview = {revision:result.revision,payload:JSON.stringify(data)};
      form.querySelector('[data-edit-panel]').hidden = true;
      const panel = form.querySelector('[data-review]');
      panel.innerHTML = reviewPanel(result.changes);
      panel.hidden = false;
      form.querySelector('[data-action="back-edit"]').hidden = false;
      form.querySelector('button[type="submit"]').textContent = 'Änderung speichern';
      form.querySelector('.dialog-error').textContent = '';
      panel.querySelector('h2').focus();
      form.closest('dialog').scrollTop = 0;
    });
    return;
  }
  const success = await mutation(path,id ? 'PATCH' : 'POST',{...data,expected_revision:preview.revision},
    'Begegnung gespeichert. Alle Links sind neu berechnet.');
  if (!success && form.isConnected) leavePreview(form,true);
  if (success && state.page === 'dashboard') { selectPlace(place_id,method); render(); }
}

root.addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.target;
  const operation = form.dataset.form;
  if (!operation || state.busy) return;
  const data = Object.fromEntries(new FormData(form));
  for (const key of ['name','host_name','username']) {
    if (!(key in data)) continue;
    data[key] = data[key].trim();
    if (!data[key]) {
      form.elements.namedItem(key).setCustomValidity('Bitte einen Namen eingeben.');
      form.elements.namedItem(key).reportValidity();
      return;
    }
  }
  if (['login','join','setup'].includes(operation)) {
    if (operation !== 'login') {
      if (data.password !== data.repeat) {
        form.elements.repeat.setCustomValidity('Die Passwörter stimmen nicht überein.');
        form.elements.repeat.reportValidity(); return;
      }
      delete data.repeat;
      data.code = operation === 'setup' ? state.setupCode || data.code.trim() : state.joinCode;
    }
    await task(async () => {
      try {
        await api('/api/'+operation,'POST',data);
      } catch (error) {
        if (operation !== 'join' || ![403,410,422].includes(error.status)) throw error;
        state.joinCode = '';
        const next = state.meta.viewer === 'anonymous' ?
          'Melde dich mit deinem Kontonamen und Passwort an. Falls du noch kein Passwort hast, bitte den Host um einen neuen Aktivierungslink.' :
          'Du bist bereits angemeldet.';
        return init('Dieser Einmallink ist ungültig, abgelaufen oder bereits verwendet. '+next);
      }
      state.joinCode = ''; state.setupCode = '';
      await init();
    });
  } else if (operation === 'create') {
    data.slots = Number(data.slots);
    await mutation('/api/runs','POST',data,'Run gespeichert. Bereite jetzt dein Team vor.','lobby');
  } else if (operation === 'account') await inviteAccount(data);
  else if (operation === 'player') {
    if (data.account_id === 'manual') delete data.account_id;
    await mutation(activeUrl()+'/players','POST',data,'Spieler hinzugefügt.');
  } else if (operation === 'edit-player' || operation === 'assign') {
    await mutation(activeUrl()+'/players/'+form.dataset.id,'PATCH',data,'Spieler aktualisiert.');
  } else if (operation === 'settings') {
    const rules = {dupes:true,legendary:'legendary' in data,corrections:'corrections' in data,surf_separate:'surf_separate' in data};
    const old = state.run.rules;
    if (state.run.encounters.length && (old.legendary !== rules.legendary || old.surf_separate !== rules.surf_separate) &&
        !confirm('Diese Änderung berechnet alle bisherigen Sperren und Links neu. Fortfahren?')) return;
    await mutation(activeUrl(),'PATCH',{name:data.name,rules},'Run-Einstellungen gespeichert.');
  } else if (operation === 'encounter') await submitEncounter(form,data);
});

function start() {
  const fragment = new URLSearchParams(location.hash.slice(1));
  state.joinCode = fragment.get('join') || '';
  state.setupCode = fragment.get('setup') || '';
  if (state.joinCode || state.setupCode) history.replaceState(null,'',location.pathname);
  init();
}
window.addEventListener('hashchange',start);
window.addEventListener('pageshow',event=>{ if (event.persisted) init(); });
start();


function leavePreview(form,keepError=false) {
  preview = null;
  form.querySelector('[data-review]').hidden = true;
  form.querySelector('[data-edit-panel]').hidden = false;
  form.querySelector('[data-action="back-edit"]').hidden = true;
  form.querySelector('button[type="submit"]').textContent = 'Vorschau';
  if (!keepError) {
    form.querySelector('.dialog-error').textContent = '';
    form.querySelector('h2').focus();
    form.closest('dialog').scrollTop = 0;
  } else form.querySelector('.dialog-error').scrollIntoView({block:'center'});
}

async function changeAccess(action,id) {
  const account = state.accounts.find(a => a.id === id);
  if (!account) return;
  const self = id === state.meta.account_id;
  const url = '/api/accounts/'+id;
  const operation = {
    'cancel-invite': [url+'/invite','DELETE',undefined,
      'Einmallink widerrufen? Ein bereits gesetztes Passwort bleibt gültig.', 'Einmallink widerrufen.'],
    'logout-all': [url+'/logout-all','POST',undefined,
      'Alle Browser dieses Kontos abmelden? Gekoppelte Spielergeräte bleiben verbunden.', 'Alle Browser des Kontos abgemeldet.'],
    suspend: [url,'PATCH',{suspended:!account.suspended},account.suspended ?
      'Konto freigeben? Ein vorhandenes Passwort gilt wieder. Geräte müssen neu gekoppelt werden.' :
      'Konto sperren? Die Sperre kann aufgehoben werden. Alle Browseranmeldungen, Gerätekopplungen und Einmallinks werden dabei dauerhaft widerrufen.',
      account.suspended ? 'Konto freigegeben.' : 'Konto gesperrt.'],
  }[action];
  const [path,method,body,question,message] = operation;
  if (!confirm(account.username+' · '+question)) return;
  await task(async () => {
    await api(path,method,body);
    if (self && action === 'logout-all') return init();
    if (account.username === state.invite?.username && action !== 'logout-all') state.invite = null;
    state.accounts = await api('/api/accounts');
    reconcileInvite();
    if (state.meta.viewer === 'host') state.accessLog = await api('/api/access-log');
    render(true);
    showFeedback(message);
  });
}
