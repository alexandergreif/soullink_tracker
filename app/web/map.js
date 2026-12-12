// The map uses classic Johto landmarks from the API; terrain is a stylized drawing.
export const statusLabels = {
  encountered: 'Im Kampf', caught: 'Gefangen', ko: 'Wildes Pokémon K. o.', run: 'Flucht', failed: 'Fang gescheitert',
};

export const methods = { land: 'Land', fish: 'Angeln', surf: 'Surfen', starter: 'Starter' };

export function linkAt(run, placeId, category) {
  return run.links.find(l => l.place_id === placeId && l.method === category);
}

export function mapGraphic(run, selected, places, escape, category = 'land') {
  const mapped = places.filter(p => Number.isFinite(p.x) && Number.isFinite(p.y));
  const linkColor = (p, fallback) => {
    const status = linkAt(run,p.id,category)?.state;
    return status ? 'var(--route-' + status + ')' : fallback;
  };
  let sea = '', forest = '', mountains = '';
  for (let y = 16; y < 138; y += 10) {
    for (let x = -56; x < 220; x += 17) sea += `<path d="M${x+(y%20)/2} ${y}h2v-1h2v1h2v1h-2v-1h-2v1h-2z" fill="var(--wave)"/>`;
  }
  for (const [x,y,w,h] of [[48,26,4,2],[50,45,2,2],[78,48,3,2],[92,67,1,4],[114,50,2,2],[60,70,3,3],[56,98,2,3],[91,107,2,2],[112,74,1,3],[77,97,1,2],[36,34,2,2],[136,91,2,1]]) {
    for (let j=0; j<h; j++) for (let i=0; i<w; i++) {
      if (i===0 && j===0 && w>1) continue;
      forest += `<path d="M${x+i*6} ${y+j*6}h2v1h1v2h1v2h-6v-2h1v-2h1z" fill="var(--forest)"/><path d="M${x+i*6} ${y+j*6+1}h2v1h1v1h-4v-1h1z" fill="var(--edge)"/>`;
    }
  }
  for (const [x, y] of [[116,22],[132,22],[140,30],[124,54],[140,62],[116,70],[144,78],[76,26],[84,32],[92,26],[60,112],[60,120]]) {
    mountains += `<path d="M${x-5} ${y+5}v-3h2v-3h2v-3h2v3h2v3h2v3z" fill="var(--mountain)"/><path d="M${x-1} ${y-4}h2v3h2v2h-6v-2h2z" fill="var(--mountain-top)"/>`;
  }
  const line = path => path.map(([x,y],i) => `${i ? 'L' : 'M'}${x} ${y}`).join(' ');
  const point = mapped.find(p => p.id === selected);
  const routes = mapped.filter(p => p.path);
  const roads = [true,false].map(border => routes.map(p =>
    `<path d="${line(p.path)}" fill="none" stroke="${border ? 'var(--path-edge)' : linkColor(p,'var(--road)')}" stroke-width="${border ? 4 : 2}" stroke-linecap="square"/>`).join('')).join('');
  const cities = mapped.filter(p => !p.path).map(p =>
    `<rect x="${p.x-3}" y="${p.y-3}" width="6" height="6" fill="var(--map-ink)"/><rect x="${p.x-2}" y="${p.y-2}" width="4" height="4" fill="${linkColor(p,p.kind === 'Stadt' ? 'var(--city)' : 'var(--water)')}"/><rect x="${p.x-2}" y="${p.y-2}" width="3" height="1" fill="#ffffff85"/>`).join('');
  const focus = point ? `<path d="M${point.x-5} ${point.y-2}v-3h3M${point.x+2} ${point.y-5}h3v3M${point.x+5} ${point.y+2}v3h-3M${point.x-2} ${point.y+5}h-3v-3" stroke="var(--map-ink)" stroke-width="1.5" fill="none"/>` : '';
  return `<svg class="region-map" viewBox="0 12 160 128" role="img" aria-label="Johto-Karte. Orte anklicken oder im Auswahlfeld auswählen.">
    ${sea}
    <path d="M26 16H144V20H152V72H156V96H152V112H132V109H118V112H108V126H104V136H48V132H44V120H40V96H44V80H40V72H32V56H24V24H26Z" fill="var(--edge)"/>
    <path d="M30 20H142V24H148V76H152V92H148V108H136V105H114V108H104V122H100V132H52V128H48V116H44V96H48V76H40V68H36V52H28V28H30Z" fill="var(--land)"/>
    <path d="M12 88H24V113H12V110H8V96H12Z" fill="var(--edge)"/><path d="M14 91H23V110H13V106H10V98H14Z" fill="var(--land)"/>
    ${forest}${mountains}<rect x="103" y="22" width="10" height="9" fill="var(--water)"/>
    ${roads}${cities}${focus}
  </svg><span class="map-focus">${point ? escape(point.name) : 'Außerhalb der Karte'}</span>`;
}

export function nearestPlace(svg, clientX, clientY, places) {
  const matrix = svg.getScreenCTM();
  if (!matrix) return null;
  const point = svg.createSVGPoint();
  point.x = clientX; point.y = clientY;
  const position = point.matrixTransform(matrix.inverse());
  const distance = p => Math.hypot(p.x - position.x, p.y - position.y);
  const mapped = places.filter(p => Number.isFinite(p.x) && Number.isFinite(p.y));
  const nearest = mapped.reduce((a,b) => distance(a) < distance(b) ? a : b);
  if (distance(nearest) <= 4) return nearest;
  // Select long roads on their whole length, including their bends.
  const onLine = mapped.find(p => p.path?.some(([x,y],i) => {
    if (!i) return false;
    const [x0,y0] = p.path[i-1];
    return position.x >= Math.min(x,x0)-2 && position.x <= Math.max(x,x0)+2 &&
      position.y >= Math.min(y,y0)-2 && position.y <= Math.max(y,y0)+2;
  }));
  return onLine || (distance(nearest) < 7 ? nearest : null);
}
