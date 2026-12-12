import { mapGraphic, linkAt, methods, statusLabels } from './map.js';
import { state, canEdit, latest, categoryOf, linkOf, actionFor, selected, statusOf } from './live.js';
const escape = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icons = {
  link: '<path d="m10 13 4-4m-6 7-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0m2 1 1-1a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-6 0"/>',
  dashboard: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  users: '<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3m1-17a3 3 0 0 1 0 6m3 11v-3a6 6 0 0 0-3-5"/>',
  admin: '<path d="M4 5h16M4 12h16M4 19h16"/><circle cx="8" cy="5" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="9" cy="19" r="2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  map: '<path d="m3 5 6-2 6 2 6-2v16l-6 2-6-2-6 2V5Zm6-2v16m6-14v16"/>',
  play: '<path d="m7 4 14 8-14 8V4Z"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  shield: '<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z"/>',
};
const icon = name => `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || icons.check}</svg>`;
const button = (action, label, primary = false, extra = '') => `<button type="button" class="button${primary ? ' primary' : ''}" data-action="${action}" ${extra}>${label}</button>`;
const field = (label, input, wide = false) => `<label class="field${wide ? ' wide' : ''}">${label}${input}</label>`;
const editionOptions = selected => ['HeartGold','SoulSilver'].map(g => `<option${g === selected ? ' selected' : ''}>${g}</option>`).join('');
const speciesName = id => state.meta.species.find(s => s.id === id)?.name || `Pokémon #${id}`;
const placeName = id => state.meta.places.find(p => p.id === id)?.name || 'Unbekannter Ort';

const shortTime = at => new Date(at).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });


const playerName = id => state.run.players.find(p => p.id === id)?.name || 'Entfernter Spieler';
const checked = enabled => enabled ? ' checked' : '';
const disabled = locked => locked ? ' disabled' : '';
const tag = (text,tone='neutral') => `<span class="tag ${tone}">${escape(text)}</span>`;
const tone = key => ({active:'good',dead:'bad',lost:'bad',open:'neutral',blocked:'warn'})[key];
const currentSpecies = e => speciesName(e.current_species_id || e.species_id);
const evolution = e => e.current_species_id && e.current_species_id !== e.species_id ? ' → '+currentSpecies(e) : '';
const categoryName = method => method === 'fish' && !state.run.rules.surf_separate ? 'Angeln + Surfen' : methods[method];
const slotName = (place,category) => placeName(place) + ' · ' + categoryName(category);
const linkButton = (place,method,text) => button('view-place',text,false,`data-place="${escape(place)}" data-method="${escape(method)}"`);

function hero(title, subtitle, eyebrow, badge = '') {
  return `<header class="hero"><div><div class="eyebrow">${eyebrow}</div><h1 tabindex="-1">${escape(title)}</h1>${subtitle ? `<p class="subtitle">${subtitle}</p>` : ''}</div>${badge ? `<span class="badge">${badge}</span>` : ''}</header>`;
}

function options(items, selected) {
  return items.map(([id,label]) => `<option value="${escape(id)}"${id === selected ? ' selected' : ''}>${escape(label)}</option>`).join('');
}

function placeOptions(selected) {
  return [...new Set(state.meta.places.map(p => p.kind))].map(kind => {
    const title = ({Stadt:'Städte',Route:'Routen',Gebiet:'Gebiete'})[kind] || kind || 'Weitere Orte';
    const group = state.meta.places.filter(p => p.kind === kind).map(p => [p.id,p.name]);
    return `<optgroup label="${escape(title)}">${options(group,selected)}</optgroup>`;
  }).join('');
}

function empty() {
  const local = state.meta.mode === 'local';
  if (!isHost()) return `${hero('Noch kein Run','Der Host kann dich über deinen Kontonamen zu einer Lobby hinzufügen. Neue Runs erscheinen hier automatisch.','Dein Team')}${button('accounts','Mein Konto')}`;
  return `<section class="empty"><div>
    ${hero('Euer erstes Abenteuer in Johto','Eröffne eine Lobby für zwei oder drei Spieler. Sobald ihr im Spiel seid, seht ihr hier eure Fangchancen und Soul Links.','HeartGold & SoulSilver')}
    ${button('new',icon('plus')+' Ersten Run erstellen',true)}
    <div class="note"><strong>${local ? 'Auf diesem PC' : 'Privates Netzwerk'}</strong>${local ? 'Zum gemeinsamen Spielen auf getrennten PCs den Tracker schließen und mit start_privat.bat im privaten Netz öffnen. Eure Runs bleiben erhalten.' : 'Lege unter Konten deine Mitspieler an und weise sie dann der Lobby zu.'}</div>
    </div><div class="map-stage preview-map" aria-hidden="true">${mapGraphic({links:[]},'newbark',state.meta.places,escape)}</div>
    </section>`;
}

function connection(p) {
  const info = p.connection || {};
  const labels = {waiting:'Wartet auf Lua',ready:'Verbunden',battle:'Im Kampf',error:'Fehler',warning:'Prüfen',offline:'Offline'};
  const alert = ['error','warning'].includes(info.state);
  const title = [info.message, info.place_id && placeName(info.place_id)].filter(Boolean).join(' · ');
  return `<span class="connection ${alert ? 'alert' : info.online ? 'online' : ''}" title="${escape(title)}">${labels[info.state] || 'Wartet auf Lua'}</span>`;
}

function warning(p) {
  const info = p.connection;
  if (!info?.message || !['error','warning'].includes(info.state)) return '';
  return `<p class="emulator-warning">${escape(info.message)}</p>`;
}

function pendingEvents() {
  const items = state.run.pending || [];
  if (!items.length) return '';
  return `<section class="note pending" role="alert"><strong>Zuordnung offen · Stand vorläufig</strong>
    ${items.map(i => `<p>${shortTime(i.at_ms)} · ${escape(playerName(i.player_id))} · ${i.kind === 'faint' ? 'Team-K. o.' : i.kind === 'evolution' ? 'Entwicklung' : 'Kampfergebnis'}${i.species_id ? ' · '+escape(speciesName(i.species_id)) : ''}${i.pokemon_id ? ' · ID '+escape(i.pokemon_id) : ''}</p>`).join('')}
    Erst weiterspielen, wenn die fehlenden Daten übertragen sind. Bei einem fehlenden Fang prüft der Host die Pokémon-ID im Verlauf.</section>`;
}

// Each symbol denotes the capture method. All graphics stay on this computer.
function pixelIcon(method) {
  const art = {
    land: '<path fill="#35604c" d="M1 3h2v1h2v2h2V4h2V2h3V1h3v7h-1v3h-2v2H9v2H6v-2H4v-2H2V8H1z"/><path fill="#97be5e" d="M2 5h2v2h2v2h1v3H5v-2H4V8H2zM9 5h2V4h2V3h1v4h-2v2h-2v2H8V7h1z"/><path fill="#dbea96" d="M9 5h2V4h2v1h-2v2H9z"/>',
    fish: '<path fill="#385a69" d="M1 8h1V6h2V4h2V3h5v2h2v1h1V4h2v9h-2v-2h-2v2H9v1H5v-1H3v-2H1z"/><path fill="#eb9271" d="M2 8h2V6h2V5h4v1h2v2h2V7h1v4h-1v-1h-3v2H8v1H5v-2H3v-1H2z"/><path fill="#fff1d2" d="M3 9h4v2H3zM4 6h3v2H4z"/><path fill="#284248" d="M4 7h2v2H4z"/>',
    surf: '<path fill="#325977" d="M1 10h2V8h2V5h2V3h2V2h4v1h2v4h-2V6h-2v2h1v2h3v4H1z"/><path fill="#73b9d1" d="M2 11h2V9h2V7h1V5h2V4h3v1h-2v4h1v2h3v2H2z"/><path fill="#e1faf9" d="M7 5h2V3h4v1h1v1h-4v1H7zM3 11h4v1H3zM11 11h3v1h-3z"/>',
    starter: '<path fill="#875739" d="M7 1h2v2h1v2h5v3h-1v1h-2v2h1v4h-3v-1H9v-1H7v1H6v1H3v-4h1V9H2V8H1V5h5V3h1z"/><path fill="#eab859" d="M7 4h2v2h5v1h-2v1h-1v3h1v3h-1v-1H9v-1H7v1H5v1H4v-3h1V8H4V7H2V6h5z"/><path fill="#ffefab" d="M7 5h2v2H7v2H5V7h2z"/>',
  };
  return `<svg class="pixel-icon ${method}" viewBox="0 0 16 16" aria-hidden="true">${art[method] || art.land}</svg>`;
}

function attempts(e, member) {
  const phase = member?.state;
  if (e?.method === 'starter' || (!e && state.method === 'starter')) {
    return phase === 'dead' ? 'Starter-Link tot' : phase === 'lost' ? 'Wahl prüfen' : e ? 'Starter gewählt' : 'Wahl ausstehend';
  }
  const n = member?.attempts ?? e?.attempt ?? 0;
  const left = member?.remaining ?? e?.remaining ?? 3;
  const count = `Versuch ${n}`;
  if (phase === 'lost' || phase === 'dead' || e?.decision === 'closed') {
    return `<span class="attempts">${n ? count+' · ' : ''}${phase === 'dead' ? 'Link tot' : 'beendet'}</span>`;
  }
  if (e?.decision === 'valid') {
    return `<span class="attempts">${count} · ${e.status === 'encountered' ? 'verbindlich' : 'gefangen'}</span>`;
  }
  return `<span class="attempts">${[1,2,3].map(i=>`<i class="${i<=n ? 'used' : ''}"></i>`).join('')}${n ? count+' · '+left+' übrig' : '3 Versuche frei'}</span>`;
}

function waitFor(link) {
  if (!link || link.state !== 'open') return '';
  const waiting = link.members.filter(m => ['search','battle'].includes(m.state));
  const names = waiting.map(m => playerName(m.player_id));
  if (!names.length) return '';
  return 'Warte auf '+new Intl.ListFormat('de').format(names)+'. Erst dann einsetzen.';
}

function playerCards() {
  const run = state.run;
  return `<div class="players" style="--player-count:${run.players.length}">${run.players.map(p => {
    const e = latest(p.id), [color,action] = actionFor(e);
    const link = e && linkOf(e);
    const self = p.id === run.viewer_id;
    const why = e?.evolution_reason || (['lost','dead','blocked'].includes(link?.state) ? link.reason :
      e?.decision === 'duplicate' ? e.reason.replace(' Weitersuchen.','') :
      e?.decision === 'valid' ? e.status === 'encountered' ? 'Erste gültige Begegnung. Sie ist verbindlich.' :
      link?.state === 'active' ? 'Alle im Team haben gefangen.' : waitFor(link) : e?.reason);
    return `<article class="player ${color}"${self ? ' data-self' : ''}>
      <div class="player-head"><span>${escape(p.name)}${self ? '<small> · Du</small>' : ''}</span>${connection(p)}</div>
      ${warning(p)}
      ${e?.source === 'lua' && e.status === 'encountered' && p.connection?.state === 'offline' ? '<p class="emulator-warning">Letzter Stand. Auf die Verbindung warten.</p>' : ''}
      ${e ? `<div class="mon">${pixelIcon(e.method)}<div>
          <strong>${escape(currentSpecies(e))} <small>Lv. ${e.level}</small></strong>
          <small>${escape(placeName(e.place_id))} · ${methods[e.method]} · ${e.source === 'manual' ? 'Manuell' : 'Lua'}</small>
        </div></div>` : `<div class="mon">${pixelIcon('starter')}<div><strong>Starter wählen</strong><small>${p.game} · Verschiedene Familien</small></div></div>`}
      <div class="directive" role="status">${escape(action)}</div>
      ${why ? `<p class="reason">${escape(why)}</p>` : ''}
      <div class="card-foot">${e ? `${attempts(e,link?.members.find(m => m.player_id === p.id))}
        ${linkButton(e.place_id,e.method,icon('map')+' Ort')}` : self ? button('lobby',icon('users')+' Zur Einrichtung') : ''}</div>
    </article>`;
  }).join('')}</div>`;
}

function mapMember(p,link) {
  const run = state.run;
  const member = link?.members.find(m => m.player_id === p.id);
  const entry = run.encounters.find(e => e.id === member?.encounter_id) ||
    run.encounters.findLast(e => !e.void && e.player_id === p.id && e.place_id === state.place && e.category === categoryOf(state.method));
  const result = entry && (entry.decision === 'duplicate' ? 'Duplikat' : entry.decision === 'conflict' ? 'Konflikt' :
    entry.decision === 'closed' ? 'Gesperrt' : member?.state === 'dead' ? 'Tot' : entry.method === 'starter' ? 'Gewählt' : statusLabels[entry.status]);
  const allowAdd = canEdit() && (member ? member.state === 'search' : !link);
  return `<div class="map-person"><div><b>${escape(p.name)}</b>
    <small>${entry ? escape(currentSpecies(entry))+' · '+result : link && ['dead','lost'].includes(link.state) ? 'Geschlossen' : 'Noch offen'}</small>
    </div><div>${attempts(entry,member)}
    <div class="actions">
    ${entry && canEdit() ? button('edit-encounter','Korrigieren',false,`data-id="${escape(entry.id)}"`) : ''}
    ${allowAdd ? button('add-encounter',icon('plus')+' Nachtrag',false,`data-player="${p.id}"`) : ''}
    </div></div></div>`;
}

function mapPanel() {
  const run = state.run, link = selected();
  const tabs = [...(state.place === 'newbark' ? ['starter'] : []),'land','fish',...(run.rules.surf_separate ? ['surf'] : [])];
  const category = categoryOf(state.method);
  return `<section class="map-panel" id="johto" aria-label="Interaktive Johto-Karte">
    <div class="map-head"><h2>${icon('map')}Johto-Karte</h2><label class="follow"><input type="checkbox" data-control="follow"${checked(state.follow)}>Meinem Spiel folgen</label></div>
    <div class="map-layout"><div class="map-stage">${mapGraphic(run,state.place,state.meta.places,escape,category)}</div>
    <div class="map-detail">${field('Fangort',`<select class="select" data-control="place">${placeOptions(state.place)}</select>`)}
      <div class="methods" role="group" aria-label="Fangchance">${tabs.map(m => {
        const slot = linkAt(run,state.place,m);
        return `<button type="button" data-action="method" data-method="${m}" aria-pressed="${m === category}" title="${statusOf(slot?.state)}">${categoryName(m)}${slot ? ' <i class="dot '+slot.state+'"></i>' : ''}</button>`;
      }).join('')}</div>
      <div class="map-result" aria-live="polite">
        ${tag('Link · '+statusOf(link?.state),tone(link?.state))}
        <p>${escape(link?.reason || (category === 'starter' ? 'Die gewählten Starter müssen zu verschiedenen Familien gehören.' : 'Bis zu drei Begegnungen pro Spieler. Nur bei Duplikaten weitersuchen.'))}</p>
      </div>
      <div class="map-people">${run.players.map(p => mapMember(p,link)).join('')}</div>
    </div></div><footer class="map-foot"><div class="map-legend"><span><i class="dot city"></i>Stadt</span>${['active','open','lost','dead','blocked'].map(s=>`<span><i class="dot ${s}"></i>${statusOf(s)}</span>`).join('')}</div>
    <span>${categoryName(category)} · Zusätzliche Orte über die Auswahl</span></footer></section>`;
}

function liveNotice() {
  const run = state.run;
  if (state.page === 'dashboard' || run.phase !== 'active') return '';
  const e = latest(run.viewer_id);
  if (!e || e.status !== 'encountered' || e.source !== 'lua') return '';
  const [color,action] = actionFor(e);
  return `<aside class="live-notice ${color}" role="status"><span>${escape(speciesName(e.species_id))} · ${escape(placeName(e.place_id))} · <b>${escape(action)}</b></span>${button('dashboard','Zum Dashboard')}</aside>`;
}

function dashboard() {
  const run = state.run;
  const active = run.links.filter(l => l.state === 'active').length;
  const started = run.phase === 'active';
  const recentDeath = run.encounters.filter(e => !e.void && e.fainted_ms && linkOf(e)?.state === 'dead').sort((a,b) => b.fainted_ms-a.fainted_ms)[0];
  return `${hero(run.name,'',started ? 'Live-Zentrale' : 'Teamvorschau',icon('link')+active+' / '+run.links.length+' Links nutzbar')}
    ${started ? playerCards() : `<div class="lobby-banner"><p>${run.players.length} von ${run.slots} Spielern in der Lobby. Der Host startet den Run, sobald alle bereit sind.</p>${button('lobby','Zur Lobby',true)}</div>`}
    ${recentDeath ? `<div class="death" role="status">Letzter Link-Tod · ${shortTime(recentDeath.fainted_ms)} · ${escape(slotName(recentDeath.place_id,recentDeath.category))} · ${escape(run.encounters.filter(e => e.place_id === recentDeath.place_id && e.category === recentDeath.category && e.decision === 'valid').map(currentSpecies).join(', '))} dauerhaft ausschließen.</div>` : ''}
    ${mapPanel()}
    <div class="section-heading"><h2>Verlauf</h2>${button('history','Alle Einträge')}</div>${feed(5)}`;
}


const nameInput = (name, value='', placeholder='Trainername') => `<input class="input" name="${name}" maxlength="24" required value="${escape(value)}" placeholder="${placeholder}">`;
const games = value => `<select class="select" name="game">${editionOptions(value)}</select>`;
const clientName = () => state.meta.native_client ? 'SoulLink.exe' : 'start_spieler.bat';
const gameSupport = '<p class="small support">Automatische Erkennung für die deutsche SoulSilver-Ausgabe IPGD, Revision 0. Andere Versionen können nur manuell erfasst werden.</p>';

function createForm() {
  return `${hero('Neuer Run','Du eröffnest die Lobby und startest den Run, sobald alle bereit sind.','Schritt 1 von 3')}
    <form class="form" data-form="create"><div class="fields">
    ${field('Wie heißt euer Run?','<input class="input" name="name" placeholder="Johto am Wochenende" maxlength="60" required>',true)}
    ${field('Dein Trainername',nameInput('host_name',state.meta.username))}
    ${field('Teamgröße','<select class="select" name="slots"><option value="2">2 Spieler</option><option value="3" selected>3 Spieler</option></select>')}
    ${field('Deine Edition',games('SoulSilver'),true)}
    </div>${gameSupport}<div class="note"><strong>Regeln für euer Team</strong>Eine Sperre je Familie. Evoli ist mehrfach erlaubt. Jede seiner Entwicklungen darf nur einmal vorkommen. Maximal drei Begegnungen je Spieler und Fangchance. Surfen zählt standardmäßig separat. Legendäre sind nach bisheriger Vorgabe ausgenommen. Du kannst diese Optionen in der Administration ändern.</div>
    <div class="form-actions">${button('dashboard','Abbrechen')}<button class="button primary" type="submit">${icon('plus')}Lobby eröffnen</button></div></form>`;
}

const isHost = () => state.meta.viewer === 'host';
const brand = `<div class="brand"><span class="brand-mark">${icon('link')}</span>Soul Link</div>`;
const usernameInput = '<input name="username" class="input" type="text" autocomplete="username" minlength="2" maxlength="24" required>';
const modeLabel = () => ({local:'Auf diesem PC',private:'Privates Netzwerk',https:'HTTPS'})[state.meta.mode] || 'Privat';

function accountChoices() {
  return state.accounts.filter(a => !a.suspended && a.id !== state.meta.account_id && !state.run.players.some(p => p.account_id === a.id));
}
function accountSelect(manual) {
  const entries = accountChoices().map(a => [a.id,a.username+(a.active ? '' : ' · ausstehend')]);
  return field('Konto',`<select class="select" name="account_id" required><option value="">Bitte auswählen</option>${options(entries,null)}${manual ? '<option value="manual">Ohne Konto · manuell</option>' : ''}</select>`) +
    '<small class="account-choice" hidden></small>';
}

function lobby() {
  const run = state.run, missing = run.slots - run.players.length, unready = run.players.filter(p => !p.ready).length;
  const started = run.phase === 'active', host = run.is_host;
  const blocked = host && !started && run.players.some(p => p.account_id &&
    !state.accounts.some(a=>a.id===p.account_id && a.active && !a.suspended));
  const startLabel = started ? 'Euer Run läuft' : blocked ? 'Noch nicht alle Konten sind aktiv' :
    missing ? `Noch ${missing} ${missing === 1 ? 'Spielerplatz' : 'Spielerplätze'} frei` :
    unready ? `${unready} ${unready === 1 ? 'Spieler ist' : 'Spieler sind'} noch nicht bereit` : 'Alle sind bereit';
  return `${hero(run.name,started ? 'Hier findet ihr eure Spielerpakete und den Verbindungsstatus.' : 'Alle bestätigen ihre Bereitschaft. Dann startet der Host den Run.',started ? 'Lobby' : 'Schritt 2 von 3 · Lobby','Host · '+escape(run.players[0].name))}
    ${host && missing && !started ? `<div class="lobby-banner"><p>Zum Beitreten braucht jeder Mitspieler ein Konto und einen Platz in der Lobby.</p>${button('accounts','Konten verwalten')}</div>` : ''}
    <div class="section-heading"><h2>Euer Team</h2><span class="small">${run.players.length} / ${run.slots} Plätze belegt</span></div>
    <ul class="roster">${run.players.map(p => {
      const self = p.id === run.viewer_id;
      const owner = host && state.accounts.find(a => a.id === p.account_id);
      return `<li><span class="avatar">${escape(Array.from(p.name)[0].toUpperCase())}</span>
        <span class="roster-name"><b>${escape(p.name)}${self ? ' · Du' : ''}${p.role === 'host' ? ' · Host' : ''}</b><small>${p.game} · ${connection(p)}${host ? ' · '+accountName(p) : ''}</small>${warning(p)}
          ${owner && (owner.suspended || !owner.active) ? accountStatus(owner) : ''}</span>
        <div class="actions">
          ${owner && (owner.suspended || !owner.active) ? button('view-account','Konto prüfen',false,`data-id="${owner.id}"`) : ''}
          ${started ? '' : `<label class="ready"><input type="checkbox" data-control="ready" data-player="${p.id}"${checked(p.ready)}${disabled(!host && !self)}>Bereit</label>`}
          ${self ? button('package','Spielerpaket',true,`data-player="${p.id}"`) : ''}
          ${host && !p.account_id && p.role !== 'host' ? button('assign','Konto zuweisen',false,`data-player="${p.id}"`) : ''}
          ${!started && (host || self) ? button('edit-player','Ändern',false,`data-player="${p.id}"`) : ''}
          ${host && p.role !== 'host' && !started ? button('remove-player','Entfernen',false,`data-player="${p.id}"`) : ''}
        </div></li>`;
    }).join('')}</ul>
    ${host && !started && missing ? `<form class="inline-form player-form" data-form="player">${accountSelect(true)}${field('Trainername',nameInput('name'))}${field('Edition',games('SoulSilver'))}<button type="submit" class="button">${icon('plus')}Spieler hinzufügen</button></form>` : ''}

    <div class="startbar"><div><strong>${startLabel}</strong><small>${started ? 'Öffnet jetzt das Lua-Skript für diesen Run.' : blocked ? 'Prüfe die markierten Konten vor dem Start.' : host ? 'Bereitschaft und Emulatorverbindung sind unabhängig.' : 'Bitte warte auf den Start durch den Host.'}</small></div>
      ${started ? button('dashboard','Zum Dashboard',true) : host ? button('start',icon('play')+' Run starten',true,disabled(missing || blocked || unready)) : ''}</div>
    <section class="setup"><h2>DeSmuME verbinden</h2>
      <ol><li>Eigenes Spielerpaket herunterladen und auf dem Spiel-PC in einen eigenen Ordner entpacken. Die Einmalkopplung ist 15 Minuten gültig.</li>
      <li><b>${clientName()}</b> mit Doppelklick starten und das Fenster offen lassen. ${state.meta.native_client ? 'Python ist im Paket enthalten.' : 'Für dieses Paket wird Python für Windows benötigt.'}</li>
      <li>In DeSmuME über <b>Tools → Lua Scripting → New Lua Script Window</b> die erzeugte <b>SoulLink.lua</b> laden. Erst nach Run-Start und mit bestätigter Verbindung den Starter wählen.</li></ol>
      <p>Das Paket enthält deinen privaten Zugang. Für weitere Runs das Lua-Skript stoppen, ausstehende Ereignisse übertragen und den Spielerclient beenden. Im selben Paket ${state.meta.native_client ? 'den neuen Run in <b>SoulLink.exe</b> auswählen' : '<b>run_wechseln.bat</b> starten'}, dann Client und Skript neu laden. Die Auswahl im Browser wechselt nur die Ansicht.</p>${gameSupport}</section>`;
}

function settings() {
  const run = state.run, host = run.is_host;
  const rules = [
    ['surf_separate','Surfen separat zählen','Bei ausgeschalteter Option teilen sich Surfen und alle drei Angeln dieselbe Fangchance.'],
    ['legendary','Legendäre Pokémon ausnehmen','Bisherige Vorgabe, standardmäßig aktiv. Legendäre sind von der Familiensperre ausgenommen. Für die Starter bleiben unterschiedliche Familien Pflicht.'],
    ['corrections','Manuelle Korrekturen erlauben','Der Host kann Begegnungen nachtragen, korrigieren oder stornieren. Der Verlauf hält jede Änderung fest.'],
  ];
  return `${hero(host ? 'Administration' : 'Spielregeln','Diese Regeln gelten für das gesamte Team.',escape(run.name),host ? 'Host' : 'Nur lesen')}
    ${host ? adminOverview() : ''}
    <div class="admin-grid"><div><form data-form="settings">
    ${host ? field('Run-Name',`<input class="input" name="name" value="${escape(run.name)}" maxlength="60" required>`) : ''}
    <div class="section-heading"><h2>Feste Regeln</h2></div>
    <ul class="rules-list">
      <li>Nur die gewählten Starter zählen. Alle müssen aus verschiedenen Entwicklungsfamilien stammen.</li>
      <li>Land und Angeln sind eigene Fangchancen je Ort. Das gilt auch für das Angeln in Städten. Alle Angeln zählen zusammen.</li>
      <li>Bis zu drei Begegnungen insgesamt je Spieler und Fangchance. Nur bei Duplikaten weitersuchen. Die erste zulässige Begegnung ist verbindlich und sperrt ihre ganze Familie sofort für alle, auch bei Fehlschlag. Der frühere Kampfbeginn hat Vorrang.</li><li>Evoli darf mehrfach gefangen werden. Jede seiner Entwicklungen darf im gesamten Run nur einmal vorkommen. Auch eine Entwicklung im Team sperrt die Zielart sofort.</li>
      <li>Drei Duplikate, ein gescheiterter Fang, Flucht oder K. o. des wilden Pokémon schließen die Chance für das Team.</li>
      <li>Erst wenn alle gefangen haben, dürft ihr den Link nutzen. Bei 0 KP eines Mitglieds stirbt der gesamte Link dauerhaft. Alle Sperren bleiben bestehen.</li>
    </ul>
    <div class="section-heading"><h2>Optionen für diesen Run</h2></div>
    ${rules.map(([key,title,detail]) => `<label class="rule"><input name="${key}" type="checkbox"${checked(run.rules[key])}${disabled(!host)}><span>${title}<small>${detail}</small></span></label>`).join('')}
    ${host ? `<div class="form-actions"><button type="submit" class="button primary">${icon('check')}Änderungen übernehmen</button></div>` : ''}</form></div>
    <aside class="admin-side"><h3>Letzte Änderungen</h3>
      ${feed(5)}
      <div class="actions">${button('history','Gesamter Verlauf')}${host ? button('access-log','Zugriffsprotokoll') : button('lobby','Zur Lobby')}</div>

</aside></div>`;
}


export function authScreen() {
  const setup = state.meta.setup_required;
  const joining = !setup && !!state.joinCode;
  const action = setup ? 'setup' : joining ? 'join' : 'login';
  const label = setup ? 'Host einrichten' : joining ? 'Passwort setzen' : 'Anmelden';
  const preview = state.meta.places?.length ? mapGraphic({links:[]},'newbark',state.meta.places,escape) : '';
  return `<main class="auth-screen">
    <header>${brand}<span>${modeLabel()}</span></header>
    <div class="auth-frame">
      <section class="auth-info"><div class="eyebrow">HeartGold & SoulSilver</div>
        <h1 tabindex="-1">${label}</h1>
        <p class="subtitle">${setup ? 'Mit dem Code im Startfenster richtest du das erste Konto für deinen Tracker ein.' : joining ? 'Mit diesem privaten Einmallink aktivierst du dein Konto oder setzt dein Passwort zurück. Beim Zurücksetzen enden alle bisherigen Sitzungen und Gerätekopplungen.' : 'Melde dich mit deinem Kontonamen und Passwort an.'}</p>
        <div data-feedback class="feedback error" role="alert"${state.message ? '' : ' hidden'}>${escape(state.message)}</div>
        <form data-form="${action}" method="post">
          ${setup && !state.setupCode ? field('Einrichtungscode','<input class="input" name="code" maxlength="256" required autocomplete="off">') : ''}
          ${joining ? '' : field('Kontoname',usernameInput)}
          ${field(action === 'login' ? 'Passwort' : 'Neues Passwort · mindestens 12 Zeichen',`<input type="password" class="input" name="password" minlength="12" maxlength="128" required autocomplete="${action === 'login' ? 'current-password' : 'new-password'}">`)}
          ${action === 'login' ? '' : field('Passwort bestätigen','<input type="password" class="input" name="repeat" minlength="12" maxlength="128" autocomplete="new-password" required>')}
          <button type="submit" class="button primary">${icon('play')}${label}</button>
        </form>
        ${joining ? button('cancel-join','Mit vorhandenem Passwort anmelden') : !setup ? '<p class="small">Für die normale Anmeldung brauchst du keinen Einmallink. Nur für den ersten Zugang oder ein neues Passwort stellt dir der Host einen privaten Link aus.</p>' : ''}
      </section>
      <div class="welcome-art" aria-hidden="true"><div class="map-stage preview-map">${preview}</div>
        <div class="welcome-caption"><span>${icon('map')} Johto</span><span>${icon('link')} Ein Run. Ein Team.</span></div></div>
    </div></main>`;
}

function accountName(p) {
  const account = state.accounts.find(a => a.id === p.account_id);
  return account ? 'Konto '+escape(account.username) : 'Ohne Konto';
}

export function accountList() {
  const rows = state.accounts.filter(a => matches('accountSearch',[
    a.username, state.run?.players.find(p=>p.account_id===a.id)?.name, ...a.devices.map(d=>d.name)
  ]));
  return rows.map(accountRow).join('') || '<p class="small">Kein passendes Konto gefunden.</p>';
}

function accountAccess() {
  const invite = state.invite;
  const purpose = invite?.reset ? 'Passwort zurücksetzen' : 'Konto aktivieren';
  return `<div class="access-setup">
    <section class="login-address">
      <h2>Normale Anmeldung</h2>
      <p>Mit Kontoname und Passwort kann sich das ganze Team hier anmelden. Ein neuer Einmallink ist dafür unnötig.</p>
      <div class="actions"><label class="field">Anmeldeadresse<input class="input" data-login-url readonly value="${escape(location.origin)}"></label>
      ${button('copy-login','Adresse kopieren')}</div>
    </section>
    <section>
      <h2>Neues Konto</h2>
      <p>Du erhältst einen privaten Aktivierungslink. Den Spielerplatz vergibst du in der Lobby.</p>
      <form class="inline-form add-account" data-form="account">${field('Kontoname · 2 bis 24 Zeichen',usernameInput)}
        <button type="submit" class="button primary">${icon('plus')}Konto anlegen</button></form>
    </section>
    </div>
    ${state.meta.mode === 'local' ? '<p class="small local-address">Diese Adressen funktionieren nur auf diesem PC. Für getrennte PCs den Tracker schließen und im privaten Netz mit start_privat.bat starten.</p>' : ''}
    ${invite ? `<section class="note invite">
      <strong>${purpose} · ${escape(invite.username)}</strong>
      <p>Privater Einmallink · ${invite.expires ? 'gültig bis '+shortTime(invite.expires) : '30 Minuten gültig'}. Teile ihn nur mit dieser Person. ${invite.reset ? 'Erst beim Einlösen wird das Passwort ersetzt. Dann enden alle bisherigen Sitzungen und Gerätekopplungen.' : 'Damit legt die Person einmalig ihr Passwort fest.'}</p>
      <div class="actions"><input class="input" aria-label="Privater Einmallink" data-invite readonly value="${escape(invite.url)}">
      ${button('copy','Einmallink kopieren',true)}${button('hide-invite','Ausblenden')}</div>
      <p>Danach genügt die normale Anmeldeadresse. Beim Verlassen dieser Seite wird der Einmallink ausgeblendet.</p>
    </section>` : ''}`;
}

function accounts() {
  const host = isHost();
  return `${hero(host ? 'Konten & Geräte' : 'Mein Konto','Verwalte Browseranmeldungen und gekoppelte Geräte. Abmelden im Browser lässt den Spielerclient verbunden.',modeLabel())}
    ${host ? accountAccess() : ''}
    <div class="section-heading"><h2>${host ? 'Konten' : 'Gekoppelte Geräte'}</h2>${state.run ? button('lobby','Zur Lobby') : ''}</div>
    ${host && state.accounts.length > 6 ? searchField('accountSearch','Konten durchsuchen','Konto, Trainer im aktuellen Run oder Gerät') : ''}
    <section class="accounts" data-results="accountSearch">${accountList()}</section>
    ${host ? `<section class="access-log" tabindex="-1"><div class="section-heading"><h2>Zugriffsprotokoll</h2>${button('refresh-access','Aktualisieren')}</div>
      ${feed(state.accessLimit,state.accessLog)}
      ${state.accessLog.length > state.accessLimit ? button('more-access','Weitere Einträge') : ''}
      </section>` : ''}`;
}

function describeChange(item) {
  if (item.action.startsWith('lua_')) return item.message.replace(/Nr\. (\d+)$/, (_,id)=>speciesName(Number(id)));
  const e = item.encounter_id && state.run?.encounters.find(entry => entry.id === item.encounter_id);
  if (!e || item.action !== 'encounter_updated' || !item.changes) return item.message;
  const labels = {species_id:'Pokémon',player_id:'Trainer',level:'Level',status:'Status',method:'Fangart',place_id:'Ort',pokemon_id:'Pokémon-ID',fainted_ms:'0 KP',started_ms:'Beginn',ended_ms:'Ende',void:'Storniert',evolution_override:'Entwicklung'};
  function show(key,v) {
    if (v == null) return key === 'evolution_override' ? 'Automatisch' : '–';
    if (key === 'evolution_override') return speciesName(v.species_id)+' · '+shortTime(v.at_ms);
    if (key.endsWith('_ms')) return shortTime(v);
    if (key === 'void') return v ? 'Ja' : 'Nein';
    if (key === 'species_id') return speciesName(v);
    if (key === 'place_id') return placeName(v);
    if (key === 'player_id') return playerName(v);
    if (key === 'method') return methods[v] || v;
    if (key === 'status') return statusLabels[v] || v;
    return v;
  }
  const fields = Object.entries(item.changes).filter(([k,v])=>labels[k] && Array.isArray(v));
  if (!fields.length) return item.message;
  return [playerName(e.player_id), 'Korrektur', ...fields.map(([k,[a,b]])=>`${labels[k]} ${show(k,a)} → ${show(k,b)}`),item.note].filter(Boolean).join(' · ');
}

function feed(limit, log=state.run.log) {
  if (!log.length) return '<p class="small">Noch keine Einträge.</p>';
  return `<ul class="feed">${log.slice(0,limit).map(item =>
    `<li>${icon(item.action.startsWith('encounter') ? 'check' : 'clock')}<span>${escape(describeChange(item))}</span><time datetime="${escape(item.at)}">${shortTime(item.at)}</time></li>`).join('')}</ul>`;
}

const searchField = (key,title,placeholder) => field(title,`<input type="search" class="input" placeholder="${placeholder}" value="${escape(state[key])}" data-search="${key}">`);
const matches = (key,parts) => parts.join(' ').toLocaleLowerCase('de').includes(state[key].trim().toLocaleLowerCase('de'));

export function familyList() {
  const run = state.run;
  const lines = run.locks.map(lock => {
    const entry = run.encounters.find(e => e.id === lock.encounter_id);
    const family = state.meta.species.filter(s => s.lock_id === lock.lock_id).map(s => s.name);
    if (!matches('lockSearch',[...family,playerName(lock.player_id),entry && placeName(entry.place_id)])) return '';
    return `<article class="family"><strong>${escape(family.join(' · ') || speciesName(lock.species_id))}</strong>
      <small>${escape(playerName(lock.player_id))} · ${escape(speciesName(lock.species_id))}${entry ? ' · '+escape(slotName(entry.place_id,entry.category)) : ''}</small></article>`;
  }).join('');
  return lines || '<p class="small">Keine passende Familiensperre.</p>';
}

function links() {
  const run = state.run;
  return `${hero('Soul Links','Nur vollständige, lebende Links sind einsetzbar.',escape(run.name),icon('link')+run.links.filter(l=>l.state==='active').length+' nutzbar')}
    <div class="link-grid"><div class="link-list">
    ${run.links.length ? run.links.map(l => `<article class="link-item">
      <div class="link-title">${tag(statusOf(l.state),tone(l.state))}${linkButton(l.place_id,l.method,escape(slotName(l.place_id,l.method))+' '+icon('map'))}</div>
      ${l.members.map(m => {
        const e = run.encounters.find(e=>e.id===m.encounter_id);
        return `<div class="member"><span>${escape(playerName(m.player_id))}</span><b>${e ? escape(currentSpecies(e)) : '—'}</b>
          <small>${({search:'Offen',battle:'Kampf',caught:'Gefangen',lost:'Verloren',dead:'Tot'})[m.state] || ''}</small></div>`;
      }).join('')}
      <p class="small">${escape(l.reason)}</p>
    </article>`).join('') : '<p class="small">Noch kein Link erfasst.</p>'}
    </div><aside class="families"><h2>Sperren · ${run.locks.length}</h2>
      <p class="small">Sperren gelten für alle Spieler und bleiben auch nach Flucht, K. o. oder Link-Tod erhalten. Evoli bleibt frei. Jede seiner Entwicklungen wird einzeln gesperrt.</p>
      ${searchField('lockSearch','Familie suchen','Pokémon, Spieler, Ort')}
      <div data-results="lockSearch">${familyList()}</div>
    </aside></div>`;
}

const decisionLabels = {valid:'Gültig',duplicate:'Duplikat',closed:'Gesperrt',conflict:'Konflikt',void:'Storniert'};
export function records() {
  const rows = state.run.encounters.slice().reverse().filter(e => matches('recordSearch',[
    playerName(e.player_id),placeName(e.place_id),speciesName(e.species_id),currentSpecies(e),methods[e.method],decisionLabels[e.decision],
    statusLabels[e.status],e.pokemon_id,e.id,e.fainted_ms ? 'Tod' : '',
  ]));
  if (!rows.length) return '<p class="small">Keine passenden Begegnungen.</p>';
  return rows.slice(0,state.recordLimit).map(e => `<article class="record">
    <div><div class="record-title">${escape(playerName(e.player_id))} · ${escape(speciesName(e.species_id)+evolution(e))} · Lv. ${e.level}</div>
      <small>${shortTime(e.started_ms)} · ${escape(placeName(e.place_id))} · ${methods[e.method]} · ${e.source === 'manual' ? 'Manuell' : 'Lua'}</small>
      <div class="record-state">${tag(decisionLabels[e.decision],e.decision === 'valid' ? 'neutral' : 'warn')} ${statusLabels[e.status]}${e.fainted_ms ? ' · 0 KP' : ''}</div>
      <small>${escape(e.evolution_reason || e.reason || '')}${e.pokemon_id ? ' · ID '+escape(e.pokemon_id) : ''}</small>
    </div>${canEdit() ? button('edit-encounter','Korrigieren',false,`data-id="${escape(e.id)}"`) : ''}</article>`).join('') +
    (rows.length > state.recordLimit ? button('more-records','Weitere Begegnungen') : '');
}

function historyPage() {
  const run = state.run;
  return `${hero('Verlauf','Alle Begegnungen nach Kampfbeginn, letzte zuerst.',escape(run.name))}
    <div class="journal"><div><div class="section-heading"><h2>Begegnungen · ${run.encounters.length}</h2>
      ${canEdit() ? button('add-encounter',icon('plus')+' Nachtrag') : ''}</div>
      ${run.rules.corrections ? '' : '<p class="small">Korrekturen sind für diesen Run deaktiviert.</p>'}
      ${searchField('recordSearch','Begegnungen durchsuchen','Spieler, Ort, Pokémon, ID oder Ergebnis')}
      <div data-results="recordSearch">${records()}</div></div>
      <aside><div class="section-heading"><h2>Änderungen & Ereignisse</h2></div>${feed(state.historyLimit)}
      ${run.log.length > state.historyLimit ? button('more-log','Weitere Ereignisse') : ''}</aside></div>`;
}

export function playerDialog(id,assign) {
  const p = state.run.players.find(p => p.id === id);
  return `<form data-form="${assign ? 'assign' : 'edit-player'}" data-id="${p.id}">
    <h2>${escape(p.name)}</h2>
    ${assign ? `<p>Die Zuordnung ist einmalig. Prüfe den Kontonamen vor dem Speichern.</p>${accountSelect(false)}${accountChoices().length ? '' : '<p class="small">Lege unter Konten zuerst ein neues Konto an.</p>'}` :
      `<div class="fields">${field('Trainername',nameInput('name',p.name))}${field('Edition',games(p.game))}</div>${gameSupport}`}
    ${dialogActions()}</form>`;
}

function dialogActions() {
  return `<p class="dialog-error" role="alert"></p><div class="form-actions">${button('close-dialog','Abbrechen')}
    <button class="button primary" type="submit">${icon('check')}Speichern</button></div>`;
}

function localDate(ms) {
  const d = new Date(ms);
  return new Date(ms-d.getTimezoneOffset()*60000).toISOString().slice(0,23);
}
function evolutionFields(e) {
  const active = e.species_id === 133 && e.status === 'caught';
  const forms = state.meta.species.filter(s => s.family_id === 133).map(s => [s.id,s.name]);
  const override = e.evolution_override;
  const at = override?.at_ms || e.evolutions?.at(-1)?.at_ms || Date.now();
  const editableTime = override?.species_id > 133;
  return `<fieldset class="evolution"${active ? '' : ' hidden disabled'}>
    <legend>Evoli-Entwicklung</legend>
    <p class="small">Automatisch übernimmt die Meldung aus dem Spiel. Jede gewählte Entwicklung sperrt diese Art zum angegebenen Zeitpunkt. Mit Evoli bleibt das Pokémon unentwickelt.</p>
    ${field('Aktuelle Form',`<select class="select" name="evolution_id">${options([[0,'Automatisch'],...forms],override?.species_id || 0)}</select>`)}
    <div data-evolution-time${editableTime ? '' : ' hidden'}>
      ${field('Entwicklung · Ortszeit',`<input type="datetime-local" name="evolved" step="0.001" class="input" value="${localDate(at)}" required${disabled(!editableTime)}>`)}
    </div></fieldset>`;
}

export function encounterDialog(playerId, e) {
  const run = state.run;
  const method = e?.method || state.method;
  const status = method === 'starter' ? 'caught' : e?.status || 'encountered';
  return `<form data-form="encounter"${e ? ` data-id="${escape(e.id)}"` : ''}>
    <section data-edit-panel>
    <h2 tabindex="-1">${e ? 'Begegnung korrigieren' : 'Begegnung nachtragen'}</h2>
    <p class="subtitle">Der Tracker berechnet die Sperren und Links des gesamten Runs neu. Diese Änderung erscheint im Verlauf.</p>
    <div class="fields">
    ${field('Spieler',`<select name="player_id" class="select"${disabled(e)}>${options(run.players.map(p=>[p.id,p.name]),e?.player_id || playerId)}</select>`)}
    ${field('Methode',`<select name="method" class="select">${options(Object.entries(methods),method)}</select>`)}
    ${field('Ort',`<select name="place_id" class="select"${disabled(method==='starter')}>${placeOptions(e?.place_id || state.place)}</select>`)}
    ${field('Pokémon',`<select name="species_id" class="select" required><option value="">Bitte auswählen</option>${options(state.meta.species.map(s=>[s.id,s.name+' · '+s.id]),e?.species_id)}</select>`)}
    ${field('Level',`<input name="level" type="number" class="input" min="1" max="100" value="${e?.level || 5}" required>`)}
    ${field('Status',`<select name="status" class="select"${disabled(method==='starter')}>${options(Object.entries(statusLabels),status)}</select>`)}
    ${field('Kampfbeginn · Ortszeit',`<input type="datetime-local" name="started" step="0.001" class="input" value="${localDate(e?.started_ms || Date.now())}" required>`,true)}
    ${field('Pokémon-ID aus Lua · 8 Hex-Zeichen, optional',`<input class="input" name="pokemon_id" maxlength="8" pattern="[a-fA-F0-9]{8}" value="${escape(e?.pokemon_id || '')}">`,true)}
    </div>
    ${e ? `${evolutionFields(e)}<label class="rule"><input name="fainted" type="checkbox"${checked(e.fainted_ms)}${disabled(status !== 'caught')}>Teammitglied auf 0 KP · kompletter Link tot</label>
    <label class="rule"><input name="void" type="checkbox"${checked(e.void)}>Fehleintrag stornieren</label>
    ${field('Grund der Korrektur', '<input class="input" name="reason" maxlength="150" placeholder="z. B. falscher Ort">')}` : ''}
    </section>
    <section data-review hidden></section>
    <p class="dialog-error" role="alert"></p>
    <div class="form-actions"><div class="actions">${button('close-dialog','Abbrechen')}
      ${button('back-edit','Anpassen',false,'hidden')}</div>
      <button class="button primary" type="submit">Vorschau</button>
    </div></form>`;
}

export function reviewPanel(changes) {
  return `<h2 tabindex="-1">Folgen der Änderung</h2>
    <p class="subtitle">Vorschau für den gesamten Run. Bis zum Speichern bleibt der aktuelle Stand erhalten.</p>
    <ul class="review-list">${changes.map(change=>`<li>${escape(change)}</li>`).join('')}</ul>
    ${changes.length ? '' : '<p class="small">Keine weiteren Regeländerungen.</p>'}`;
}

export function shell() {
  const run = state.run;
  const host = isHost();
  const content = state.page === 'accounts' ? accounts() : state.page === 'new' ? createForm() : !run ? empty() :
    ({dashboard,lobby,admin:settings,links,history:historyPage})[state.page]();
  const nav = [['dashboard','dashboard','Dashboard'],['lobby','users','Lobby'],['links','link','Soul Links'],['history','clock','Verlauf'],['admin','admin',host?'Administration':'Regeln'],['accounts','shield',host?'Konten':'Mein Konto']];
  return `<aside class="sidebar">${brand}<nav class="nav" aria-label="Hauptmenü">${nav.map(([page,ic,label]) =>
    `<button type="button" data-action="${page}"${page === state.page ? ' aria-current="page"' : ''}${disabled(!run && !['dashboard','accounts'].includes(page))}>${icon(ic)}${label}</button>`).join('')}</nav>
    ${host ? button('new',icon('plus')+' Neuer Run',true,'data-new-run') : ''}
    <footer class="sidebar-footer"><strong>HeartGold / SoulSilver</strong><p>Ein Run. Ein Team.</p><span>${modeLabel()}</span></footer></aside>
    <main class="main"><div class="topbar"><div class="identity"><span class="host-label">${escape(state.meta.username)} · ${host ? 'Host' : 'Spieler'}</span>
      ${button('logout','Abmelden')}</div>
      ${state.runs.length ? `<label class="field run-picker">Aktueller Run<select class="select" data-control="run">${options(state.runs.map(r=>[r.id,r.name]),run?.id)}</select></label>` : ''}
    </div>
    <div data-feedback class="feedback${state.error ? ' error' : ''}" role="${state.error ? 'alert' : 'status'}" aria-live="polite"${!state.message ? ' hidden' : ''}>${escape(state.message)}</div>
    ${run && !['accounts','new'].includes(state.page) ? (state.page === 'admin' && host ? '' : pendingEvents())+liveNotice() : ''}
    ${content}</main>`;
}


function accountStatus(account) {
  if (!account) return tag('Ohne Konto');
  return account.suspended ? tag('Gesperrt','bad') :
    account.active ? tag('Aktiv','good') : tag('Aktivierung offen','warn');
}

function trainerRow(p) {
  const account = state.accounts.find(a => a.id === p.account_id);
  const devices = account?.devices || [];
  const inRun = devices.filter(d => d.run_id === state.run.id && d.player_id === p.id);
  const info = p.connection || {};
  const trouble = ['error','warning'].includes(info.state);
  const title = info.place_id ? placeName(info.place_id) : p.game;
  const deviceLabel = inRun.length ? inRun.map(d => d.name).join(', ') : devices.length ?
    'Kopplung in anderem Run' : 'Kein Gerät gekoppelt';
  return `<article class="trainer-row">
    <div><b>${escape(p.name)}${p.id === state.run.viewer_id ? ' · Du' : ''}</b>
      <small>${accountName(p)}${account?.suspended ? ' · Gesperrt' : account && !account.active ? ' · Aktivierung offen' : ''}</small>
    </div>
    <div>${connection(p)}<small class="${trouble ? 'danger' : ''}">${escape(trouble ? info.message : title)}</small></div>
    <div><span>${escape(deviceLabel)}</span><small>${inRun.some(d=>d.online) ? 'Zuletzt gerade eben' : inRun.some(d=>d.last_seen) ? 'Zuletzt '+shortTime(inRun.map(d=>d.last_seen).filter(Boolean).sort().at(-1)) : p.game}</small></div>
    ${account ? button('view-account','Konto öffnen',false,`data-id="${account.id}"`) : button('assign','Konto zuweisen',false,`data-player="${p.id}"`)}
  </article>`;
}

function adminIssues() {
  const run = state.run;
  const issues = [];
  for (const p of run.players) {
    const account = state.accounts.find(a=>a.id===p.account_id);
    const info = p.connection;
    const open = account ? button('view-account','Konto prüfen',false,`data-id="${account.id}"`) :
      button('assign','Zuweisen',false,`data-player="${p.id}"`);
    if (!account || account.suspended || !account.active) {
      issues.push([p.name+' · '+(!account ? 'Kein Konto zugeordnet' : account.suspended ? 'Konto gesperrt' : 'Aktivierung ausstehend'),open]);
    } else if (['error','warning'].includes(info?.state)) {
      const owner = p.name === account.username ? p.name : p.name+' · Konto '+account.username;
      issues.push([owner+' · '+info.message,button('lobby','Verbindung prüfen')]);
    } else if (run.phase === 'active' && (!info?.online || info.state === 'waiting')) {
      issues.push([p.name+' · '+(info?.state === 'waiting' ? 'Wartet auf das Lua-Skript.' : 'Kein aktuelles Signal.'),button('lobby','Zur Einrichtung')]);
    }
  }
  for (const item of run.pending || []) {
    const title = ({faint:'0 KP',result:'Kampfende',evolution:'Entwicklung'})[item.kind] || 'Ereignis';
    issues.push([`${playerName(item.player_id)} · ${title} ohne Zuordnung · ${shortTime(item.at_ms)}${item.pokemon_id ? ' · '+item.pokemon_id : ''}`,
      button('track-record','Verlauf prüfen',false,`data-search-id="${escape(item.pokemon_id || '')}"`)]);
  }
  for (const e of run.encounters.slice().reverse()) {
    if (e.void) continue;
    const offline = !run.players.find(p=>p.id === e.player_id)?.connection?.online;
    const missing = e.status === 'encountered' && e.source === 'lua' && offline;
    if (e.decision !== 'conflict' && !e.evolution_conflict && !missing) continue;
    const label = missing ? 'Kampf ohne Ergebnis. Auf Übertragung warten.' : e.evolution_reason || e.reason;
    issues.push([playerName(e.player_id)+' · '+currentSpecies(e)+' · '+label,
      canEdit() ? button('edit-encounter','Korrektur prüfen',false,`data-id="${escape(e.id)}"`) :
        button('track-record','Verlauf öffnen',false,`data-search-id="${escape(e.id)}"`)]);
  }
  return `<section class="ops-alerts">
    <h2>Zu prüfen · ${issues.length}</h2>
    ${issues.length ? issues.map(([label,buttonHtml])=>`<div><span>${escape(label)}</span>${buttonHtml}</div>`).join('') :
      `<p>${icon('check')} Keine offenen Hinweise.</p>`}
    </section>`;
}

function adminOverview() {
  const r = state.run;
  const online = r.players.filter(p => p.connection?.online && ['ready','battle'].includes(p.connection.state)).length;
  const linked = r.links.filter(l=>l.state==='active').length;
  return `<section class="operations">
    <div class="section-heading"><h2>Team & Verbindung</h2>${button('lobby',icon('users')+' Lobby öffnen')}</div>
    <div class="trainers">${r.players.map(trainerRow).join('')}</div>
    <div class="ops-stats"><span>${online} / ${r.slots} verbunden</span>
      <span>${r.encounters.length} Begegnungen</span><span>${linked} / ${r.links.length} Links nutzbar</span></div>
    <div class="ops-grid">
      ${adminIssues()}
      <aside><h2>Verlauf & Korrekturen</h2>
        <p>${r.phase === 'lobby' ? 'Nach dem Start kannst du Begegnungen überprüfen.' : canEdit() ? 'Prüfe die Folgen für alle Links vor dem Speichern.' : 'Manuelle Korrekturen sind ausgeschaltet.'}</p>
        <div class="actions">${button('history',icon('clock')+' Verlauf öffnen')}${canEdit() ? button('add-encounter',icon('plus')+' Nachtrag') : ''}</div>
      </aside>
    </div>
  </section>`;
}

function deviceRow(d) {
  const assigned = state.runs.find(r => r.id === d.run_id);
  const player = state.run?.players.find(p=>p.id === d.player_id);
  const label = [assigned?.name,player?.name].filter(Boolean).join(' · ');
  return `<div class="device">
    <div><b>${escape(d.name)}</b>${tag(d.online ? 'Online' : 'Offline',d.online ? 'good' : 'neutral')}
    <small>${escape(label || 'Kein bekannter Run')} · Gekoppelt ${shortTime(d.created_at)}</small>
    <small>${d.last_seen ? 'Letztes Signal '+shortTime(d.last_seen) : 'Noch kein Signal'}</small></div>
    ${button('revoke','Zugang widerrufen',false,`data-id="${d.id}"`)}</div>`;
}

function accountRow(a) {
  const host = isHost(), self = a.id === state.meta.account_id;
  const player = state.run?.players.find(p=>p.account_id===a.id);
  const target = `data-id="${a.id}"`;
  const isPending = a.invite_expires_at && Date.parse(a.invite_expires_at) > Date.now();
  return `<article class="account${state.selectedAccount === a.id ? ' selected-account' : ''}" tabindex="-1" data-account="${a.id}">
    <div class="account-top"><strong>${escape(a.username)}${self ? ' · Du' : ''}</strong>${accountStatus(a)}
      <small>${a.devices.length} ${a.devices.length === 1 ? 'Gerät' : 'Geräte'}</small>
    </div>
    ${player ? `<p class="small">Im aktuellen Run als <b>${escape(player.name)}</b> · ${player.game}</p>` : ''}
    ${a.suspended ? '<p class="small danger">Zugang gesperrt. Nach Freigabe müssen die Geräte neu gekoppelt werden.</p>' : ''}
    ${isPending && host ? `<p class="small">${a.active ? 'Passwortlink' : 'Aktivierungslink'} gültig bis ${shortTime(a.invite_expires_at)}</p>` : ''}
    <div class="actions">
      ${host && !self && !a.suspended ? button('reinvite',a.active ? 'Link zum Zurücksetzen' : 'Neuer Aktivierungslink',false,target) : ''}
      ${host && !self && isPending ? button('cancel-invite','Link widerrufen',false,target) : ''}
      ${!a.suspended && a.active ? button('logout-all','Alle Browser abmelden',false,target) : ''}
      ${host && !self ? button('suspend',a.suspended ? 'Konto freigeben' : 'Konto sperren',false,target) : ''}
    </div>
    ${a.devices.map(deviceRow).join('')}
  </article>`;
}
