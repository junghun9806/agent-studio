import { edgePath, width } from './graph.js';
import { language } from './i18n.js';

export function drawRoutes({d,p,visible,selection,choose,esc,inspect,activateTreeAgent = choose}) {
  const layer = document.querySelector('#edges g');
  const membership = language === 'ko' ? '소속' : 'Membership';
  const links = p.links.map(({group,id}) => {
    const a = p.departments[group].header, b = p.visible[id];
    const title = membership + ' · ' + (d.groups[group].name || group) + ' · ' + (d.agents[id].name || id);
    const owner = p.owners.get(id).at(-1) === group;
    const side = Math.abs(a.x-b.x) < width/2 ? (owner ? -1 : 1) : Math.sign(a.x-b.x);
    const start = Math.abs(a.x-b.x) < width/2 ? side : -side;
    const end = b.x + side*width/2;
    return `<path class="membership-link" role="button" tabindex="0" aria-label="${esc(title)}" data-membership="${esc(group)}" data-member-link="${esc(id)}"
      d="M${a.x+start*a.w/2},${a.y} Q${end+side*26},${a.y} ${end},${b.y}"><title>${esc(title)}</title></path>`;
  });
  const edges = p.routes.map(({a,b,indices,internal}) => {
    if (!a || !b || internal) return '';
    const path = edgePath(a,b,visible), first = indices[0];
    const label = indices.map(i => {
      const {source,target} = d.connections[i];
      return esc(source) + ' → ' + esc(target);
    }).join(', ');
    const count = indices.length > 1
      ? `<text class="route-count"><textPath href="#route-${first}" startOffset="50%">×${indices.length}</textPath></text>` : '';
    return `<g data-edge="${first}" data-indices="${indices}" tabindex="0" role="button"
        aria-label="${label}" aria-pressed="${indices.includes(selection)}">
      <title>${label}</title><path d="${path}" class="hit"/><path id="route-${first}" d="${path}" marker-end="url(#arrow)"/>${count}</g>`;
  });
  layer.innerHTML = links.join('') + edges.join('');
  layer.querySelectorAll('[data-membership]').forEach(el => {
    el.onpointerdown = event => event.stopPropagation();
    el.onclick = () => activateTreeAgent(el.dataset.memberLink);
  });
  layer.querySelectorAll('[data-edge]').forEach(el => {
    const indices = el.dataset.indices.split(',').map(Number);
    el.onclick = () => indices.length > 1 ? inspect(indices) : choose(indices[0]);
  });
  layer.querySelectorAll('[data-edge],[data-membership]').forEach(el => {
    el.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        event.stopPropagation();
        el.onclick();
      }
    };
  });
}
