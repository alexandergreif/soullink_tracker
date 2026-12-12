import { linkAt } from './map.js';

export const state = {
  meta: null, runs: [], run: null, page: 'dashboard', place: 'newbark', method: 'starter',
  busy: false, message: '', error: false, offline: false, invite: null, joinCode: '', setupCode: '', accounts: [], accessLog: [], accessLimit: 12, selectedAccount: null,
  lockSearch: '', recordSearch: '', accountSearch: '', historyLimit: 30, recordLimit: 30, follow: true,
};

export const canEdit = () => state.run?.is_host && state.run.phase === 'active' && state.run.rules.corrections;
export const categoryOf = method => method === 'surf' && !state.run.rules.surf_separate ? 'fish' : method;
export const linkOf = e => linkAt(state.run, e.place_id, e.category || categoryOf(e.method));
export const selected = () => linkAt(state.run, state.place, categoryOf(state.method));
export const latest = playerId => state.run.encounters.findLast(e => !e.void && e.player_id === playerId);
export const statusOf = state => ({active:'Nutzbar',open:'Offen',lost:'Verloren',dead:'Tot',blocked:'Blockiert'})[state] || 'Offen';

export function followViewer() {
  const run = state.run;
  if (!run || !state.follow) return;
  const own = latest(run.viewer_id);
  const position = run.players.find(p => p.id === run.viewer_id)?.connection?.place_id;
  // A live battle has priority over the last reported overworld position.
  const here = own?.status === 'encountered' ? own.place_id : position || own?.place_id;
  state.place = here || 'newbark';
  state.method = own && own.place_id === here ? own.method : here && here !== 'newbark' ? 'land' : 'starter';
}

export function actionFor(e) {
  if (!e) return ['neutral','Warte auf die erste Begegnung'];
  const link = linkOf(e);
  if (e.decision === 'conflict') return ['bad','Konflikt · Wahl korrigieren'];
  if (link?.state === 'dead') return ['bad','Link tot · Nicht einsetzen'];
  if (link?.state === 'lost') {
    if (e.decision === 'duplicate' && e.attempt === 3) return ['bad','3 Duplikate · Chance verloren'];
    return ['bad','Chance verloren · Nicht einsetzen'];
  }
  if (link?.state === 'blocked' || e.evolution_conflict) return ['bad','Entwicklung prüfen · Nicht einsetzen'];
  if (e.decision === 'closed') return ['bad','Chance belegt · Nicht fangen'];
  if (e.decision === 'duplicate') return ['warn','Duplikat · Weitersuchen'];
  if (e.decision !== 'valid') return ['warn','Entscheidung prüfen'];
  if (e.status === 'encountered') return ['good','Jetzt fangen'];
  if (e.status === 'caught') return link?.state === 'active'
    ? ['good','Link aktiv · Einsetzbar'] : ['neutral','Gefangen · Auf das Team warten'];
  return ['bad','Chance verloren · Nicht einsetzen'];
}
