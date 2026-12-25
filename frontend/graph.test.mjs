import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { canvasProjection, copyCards, pasteCards, bounds, camera, clampZoom, focusCamera, departmentProjection, edgePath, nodes, removeNode, reveal, revealBounds, route, groupDiagnostics, searchOccurrences, sidebarTree, suggestedPath, zoomAt } from './graph.js';

test('cycle fallback root folding keeps members, endpoints and saved routing intact', () => {
  const d = structuredClone(nested);
  d.groups.research.parent = 'analysis';
  const original = structuredClone(d), tree = sidebarTree(d);
  assert.ok(tree.roots.some(root => root.id === 'research'));
  const expanded = departmentProjection(d), folded = departmentProjection(d,new Set(['structure','research']));
  assert.equal(folded.visible['evidence-reviewer'],undefined);
  assert.deepEqual(folded.endpoint('evidence-reviewer'),folded.departments.structure.header);
  assert.deepEqual(folded.visible['review-writer'],expanded.visible['review-writer']);
  assert.deepEqual(folded.departments.research.rect,expanded.departments.research.rect);
  assert.ok(folded.departments.research.references.includes('evidence-reviewer'));
  assert.equal(departmentProjection(d).visible['evidence-reviewer'].x,d.agents['evidence-reviewer'].x);
  assert.deepEqual(d,original);
  assert.deepEqual(d.connections,original.connections);
  const shared = departmentProjection(nested);
  assert.equal(shared.owner.get('evidence-reviewer'),'research');
  assert.ok(shared.departments.structure.references.includes('evidence-reviewer'));

  const researchOwned = structuredClone(d);
  researchOwned.groups.structure.agents = researchOwned.groups.structure.agents.filter(id => id !== 'evidence-reviewer');
  researchOwned.groups.structure.membership_only = researchOwned.groups.structure.membership_only.filter(id => id !== 'evidence-reviewer');
  const snapshot = structuredClone(researchOwned);
  const open = departmentProjection(researchOwned);
  const shut = departmentProjection(researchOwned,new Set(['research']));
  assert.equal(open.owner.get('evidence-reviewer'),'research');
  assert.ok(open.departments.research.owned.includes('evidence-reviewer'));
  assert.equal(shut.visible['evidence-reviewer'],undefined);
  assert.deepEqual(shut.endpoint('evidence-reviewer'),shut.departments.research.header);
  for (const connection of researchOwned.connections.filter(edge =>
    edge.source === 'evidence-reviewer' || edge.target === 'evidence-reviewer')) {
    const id = connection.source === 'evidence-reviewer' ? connection.source : connection.target;
    assert.deepEqual(shut.endpoint(id),shut.departments.research.header);
  }
  const reopened = departmentProjection(researchOwned);
  assert.deepEqual(reopened.visible,open.visible);
  assert.deepEqual(reopened.endpoint('evidence-reviewer'),researchOwned.agents['evidence-reviewer']);
  assert.deepEqual(researchOwned,snapshot);
  assert.deepEqual(researchOwned.connections,snapshot.connections);
});

const example = name => JSON.parse(readFileSync(new URL('../agent-designer/examples/'+name+'.json',import.meta.url)));
const taskflow = example('task-review');
const nested = example('nested-teams');
const nestedKo = JSON.parse(readFileSync(new URL('../agent-designer/examples/ko/nested-teams.json',import.meta.url)));

test('shipped nested teams retain canonical identities, deep paths and empty groups in both languages', () => {
  for (const d of [nested,nestedKo]) {
    const snapshot = structuredClone(d);
    const tree = sidebarTree(d);
    const walk = node => [node.id,...node.children.flatMap(walk)];
    assert.deepEqual(tree.roots.flatMap(walk),['research','analysis','structure','icons','glyphs','empty']);
    assert.deepEqual(tree.roots.find(root => root.id === 'empty').members,[]);
    assert.deepEqual(tree.ungrouped,['review-writer']);
    assert.deepEqual(searchOccurrences(d,'search-planner').map(hit => hit.groups),[['structure','icons','glyphs']]);
    assert.deepEqual(searchOccurrences(d,'evidence-reviewer').map(hit => hit.groups),[['research','analysis'],['structure']]);
    assert.equal(Object.keys(d.agents).length,3);
    assert.deepEqual(groupDiagnostics(d),[]);
    assert.deepEqual(d,snapshot);
  }
  assert.equal(nested.agents['search-planner'].name,'Icon Designer');
  assert.equal(nested.agents['evidence-reviewer'].name,'Result Analyst');
  assert.deepEqual(nestedKo.connections.map(({source,target}) => [source,target]),
    nested.connections.map(({source,target}) => [source,target]));
});

test('projects without groups expose all agents as ungrouped and empty projects search safely', () => {
  const d = structuredClone(taskflow);
  assert.deepEqual(sidebarTree(d),{roots:[],ungrouped:Object.keys(d.agents)});
  assert.deepEqual(searchOccurrences(d,'search-planner').map(hit => hit.groups),[[]]);
  assert.deepEqual(groupDiagnostics(d),[]);
  d.agents = {};
  assert.deepEqual(sidebarTree(d),{roots:[],ungrouped:[]});
  assert.deepEqual(searchOccurrences(d,'any'),[]);
  assert.deepEqual(groupDiagnostics(d),[]);
});

test('viewport uses node centers, leaves source data intact and keeps the zoom anchor', () => {
  const snapshot = structuredClone(taskflow);
  const all = nodes(taskflow);
  const view = camera(all,990,800);
  assert.deepEqual(bounds(all),{x:28,y:108,w:694,h:124});
  assert.equal(view.x + view.z * all['evidence-reviewer'].x,495);
  assert.equal(view.y + view.z * all['evidence-reviewer'].y,400);
  const zoom = zoomAt(view,200,115,1.9);
  assert.ok(Math.abs((200-view.x)/view.z - (200-zoom.x)/zoom.z) < 1e-8);
  assert.ok(Math.abs((115-view.y)/view.z - (115-zoom.y)/zoom.z) < 1e-8);
  assert.deepEqual(taskflow,snapshot);
});

test('focused projected bounds fit a usable rectangle without changing shared or cyclic designs', () => {
  const malformed = structuredClone(nested);
  malformed.groups.research.parent = 'analysis';
  for (const d of [nested,malformed]) {
    const original = structuredClone(d), p = departmentProjection(d);
    for (const id of ['empty','research','structure']) {
      const group = p.departments[id];
      for (const items of [{group:group.rect,...Object.fromEntries(group.references.map(ref => [ref,d.agents[ref]]))},
        {group:group.header}]) for (const rect of [
          {left:110,top:180,right:900,bottom:650},
          {left:8,top:115,right:210,bottom:240}]) {
        const view = focusCamera(items,rect), b = bounds(items);
        assert.ok(view && Number.isFinite(view.z) && view.z > 0);
        assert.ok(view.x+b.x*view.z >= rect.left-1e-8);
        assert.ok(view.y+b.y*view.z >= rect.top-1e-8);
        assert.ok(view.x+(b.x+b.w)*view.z <= rect.right+1e-8);
        assert.ok(view.y+(b.y+b.h)*view.z <= rect.bottom+1e-8);
      }
    }
    assert.deepEqual(d,original);
  }
  assert.equal(focusCamera({group:{x:0,y:0,w:200,h:100}}, {left:10,right:10,top:0,bottom:100}),null);
});

test('tree navigation reserves control space only above 310 pixels high', () => {
  assert.deepEqual(revealBounds(320,310),{left:12,right:308,top:8,bottom:302});
  assert.deepEqual(revealBounds(320,311),{left:12,right:308,top:80,bottom:181});
  const view = Object.freeze({x:0,y:0,z:1});
  const node = Object.freeze({x:600,y:900,w:200,h:100});
  assert.equal(reveal(view,node,revealBounds(24,800)),view);
  const rect = revealBounds(124,800);
  assert.deepEqual(rect,{left:12,right:112,top:80,bottom:670});
  const next = reveal(view,node,rect);
  assert.deepEqual(next,{x:-238,y:-75,z:.5});
  assert.equal(reveal(next,node,rect),next);
});

test('manual zoom preserves the pointer anchor at both limits and at reset', () => {
  const view = Object.freeze({x:-10,y:30,z:2});
  for (const [requested,expected] of [[0,.001],[.001,.001],[1,1],[3,3],[3.6,3]]) {
    const next = zoomAt(view,190,130,clampZoom(requested));
    assert.equal(next.z,expected);
    assert.equal(next.x + 100*next.z,190);
    assert.equal(next.y + 50*next.z,130);
  }
});

test('reveal translates only as needed, preserves zoom and source geometry', () => {
  const view = {x:0,y:0,z:1}, rect = {left:20,top:30,right:320,bottom:230};
  const center = {x:160,y:120};
  assert.equal(reveal(view,center,rect),view);
  for (const [node,axis,delta] of [
    [{x:0,y:120},'x',117], [{x:400,y:120},'x',-177],
    [{x:160,y:0},'y',92], [{x:160,y:400},'y',-232]
  ]) {
    const result = reveal(view,node,rect);
    assert.equal(result[axis],delta);
    assert.equal(result.z,1);
    assert.equal(result[axis === 'x' ? 'y' : 'x'],0);
    assert.equal(reveal(result,node,rect),result);
  }
  const zoomed = {x:-100,y:-50,z:2};
  assert.equal(reveal(zoomed,{x:150,y:110},{left:0,top:0,right:400,bottom:300}),zoomed);
  const tight = {left:40,top:60,right:220,bottom:160};
  const large = {x:500,y:400};
  const shrunk = reveal(zoomed,large,tight);
  assert.equal(shrunk.z,Math.min(2,180/194,100/124));
  assert.equal(shrunk.x + large.x*shrunk.z,130);
  assert.equal(shrunk.y + large.y*shrunk.z,110);
  assert.equal(reveal(shrunk,large,tight),shrunk);
  assert.equal(reveal(view,large,{left:0,top:0,right:0,bottom:100}),view);
  assert.equal(reveal(view,null,rect),view);
  assert.deepEqual(large,{x:500,y:400});
});

test('proposed path ends before a cycle, original cycle retained', () => {
  const d = structuredClone(taskflow);
  d.connections.push({source:'review-writer',target:'search-planner'});
  assert.deepEqual(suggestedPath(d),['search-planner','evidence-reviewer','review-writer']);
  assert.equal(d.connections.length,3);
  d.channels.chat = {};
  d.connections.push({source:'chat',target:'search-planner'});
  assert.deepEqual(suggestedPath(d),['chat','search-planner','evidence-reviewer','review-writer']);
});

test('edits enforce the desktop routing rules without banning cycles', () => {
  const d = structuredClone(taskflow);
  d.channels = {telegram:{},webchat:{}};
  d.connections.push({source:'telegram',target:'search-planner'});
  assert.ok(route(d,'search-planner','search-planner'));
  assert.ok(route(d,'search-planner','evidence-reviewer'));
  assert.ok(route(d,'telegram','evidence-reviewer'));
  assert.ok(route(d,'webchat','telegram'));
  assert.ok(route(d,'review-writer','webchat'));
  assert.equal(route(d,'telegram','review-writer',2),'');
  assert.equal(route(d,'review-writer','telegram'),'');
  assert.equal(route(d,'review-writer','search-planner'),'');
  const all = nodes(taskflow);
  assert.match(edgePath(all['search-planner'],all['review-writer'],all),/H/);
});

test('deletion removes only references to the selected agent', () => {
  const d = example('experiment-analysis');
  const before = structuredClone(d);
  d.groups.review.membership_only = ['reviewer'];
  d.groups.review.entry_agent = 'reviewer';
  d.connections.push({source:'analyst',target:'reviewer'});
  d.custom = {keep:true};
  removeNode(d,'reviewer');
  assert.deepEqual(d.groups.review.agents,[]);
  assert.deepEqual(d.groups.review.membership_only,[]);
  assert.equal(Object.hasOwn(d.groups.review,'entry_agent'),false);
  assert.deepEqual(d.connections,[]);
  assert.deepEqual(d.resources,before.resources);
  assert.deepEqual(d.custom,{keep:true});
});

test('sidebar keeps direct and shared memberships, fallback roots and input unchanged', () => {
  const d = {
    agents:{icon:{},analyst:{},loose:{}},
    groups:{
      team:{agents:['icon','analyst','analyst','missing'],membership_only:['analyst']},
      subgroup:{parent:'team',agents:['icon']},
      other:{membership_only:['analyst']},
      empty:{agents:[]},
      orphan:{parent:'missing',agents:['missing']},
      self:{parent:'self'},
      cycleA:{parent:'cycleB'},cycleB:{parent:'cycleA'}
    }
  };
  const snapshot = structuredClone(d);
  const freeze = value => {
    if (value && typeof value === 'object') {
      Object.values(value).forEach(freeze);
      Object.freeze(value);
    }
  };
  freeze(d);
  const tree = sidebarTree(d);
  assert.deepEqual(tree.roots.map(group => group.id),
    ['team','other','empty','orphan','self','cycleA']);
  assert.deepEqual(tree.roots[0].members,['icon','analyst']);
  assert.deepEqual(tree.roots[0].children.map(group => group.id),['subgroup']);
  assert.deepEqual(tree.roots[0].children[0].members,['icon']);
  assert.deepEqual(tree.roots[1].members,['analyst']);
  assert.deepEqual(tree.roots[3].members,[]);
  assert.deepEqual(tree.roots[5].children.map(group => group.id),['cycleB']);
  assert.deepEqual(tree.ungrouped,['loose']);
  assert.deepEqual(sidebarTree({agents:{},groups:{}}),{roots:[],ungrouped:[]});
  assert.deepEqual(sidebarTree(d),tree);
  assert.deepEqual(d,snapshot);
});

test('sidebar resolves HTML-sensitive IDs by exact identity, not labels or selectors', () => {
  const id = 'agent<&"';
  const groupId = 'group<&"';
  const d = {agents:{[id]:{name:'A < B'},other:{}},groups:{[groupId]:{agents:[id,id,'missing<&"']}}};
  const snapshot = structuredClone(d);
  assert.deepEqual(sidebarTree(d),{
    roots:[{id:groupId,members:[id],children:[]}],ungrouped:['other']
  });
  assert.deepEqual(d,snapshot);
});

test('search occurrences distinguish shared membership and duplicate paths without edits', async () => {
  const {searchOccurrences} = await import('./graph.js');
  const id = 'a<&"/b', other = 'a', third = 'third';
  const d = {agents:{[id]:{name:'Same <&"'},[other]:{name:'Same <&"'},[third]:{name:'Same <&"'},loose:{name:'Loose'}},
    groups:{root:{name:'R / <&"',agents:[id,id,'missing']},
      child:{name:'Twin',parent:'root',membership_only:[id,other]},
      same:{name:'Twin',parent:'root',agents:[third]},
      empty:{name:'Empty',agents:[]},orphan:{parent:'missing'},
      self:{parent:'self'},cycleA:{parent:'cycleB',agents:[other]},cycleB:{parent:'cycleA'}}};
  const snapshot = structuredClone(d);
  const freeze = value => { if (value && typeof value === 'object') { Object.values(value).forEach(freeze); Object.freeze(value); } };
  freeze(d);
  const found = searchOccurrences(d,' same ');
  assert.deepEqual(found.map(x => [x.id,x.groups]),[
    [id,['root']],[id,['root','child']],[other,['root','child']],
    [third,['root','same']],[other,['cycleA']]]);
  assert.equal(new Set(found.map(x => x.key)).size,found.length);
  assert.ok(found.slice(1,4).every(x => x.path === 'R / <&" / Twin / Same <&"'));
  assert.ok(found.slice(1,4).every(x => x.display.includes(x.key)));
  assert.equal(found[0].display,found[0].path);
  assert.deepEqual(searchOccurrences(d,'loose').map(x => x.groups),[[]]);
  assert.deepEqual(searchOccurrences(d,id).map(x => x.id),[id,id]);
  assert.deepEqual(searchOccurrences(d,'no match'),[]);
  assert.deepEqual(searchOccurrences(d,'  '),[]);
  assert.deepEqual(searchOccurrences({agents:{},groups:{}},'any'),[]);
  assert.deepEqual(d,snapshot);
});

test('group diagnostics identify missing parents and cycle participants without losing descendants', () => {
  assert.deepEqual(groupDiagnostics({agents:{},groups:{}}),[]);
  assert.deepEqual(groupDiagnostics({agents:{},groups:{root:{parent:''},child:{parent:'root'},none:{parent:null}}}),[]);
  const missing = 'absent<&"', orphan = 'orphan<&"';
  const d = {agents:{shared:{name:'Result Analyst'},icon:{name:'Icon Designer'},loose:{}},groups:{
    descendant:{name:'Twin',parent:'cycleA',agents:['shared']},
    [orphan]:{name:'Twin <&"',parent:missing,agents:[]},
    orphanChild:{parent:orphan,agents:['icon']},
    cycleA:{name:'Twin',parent:'cycleB',membership_only:['shared']},
    cycleB:{name:'Twin',parent:'cycleA',agents:[]},
    self:{parent:'self',agents:[]},
    follower:{parent:'self',agents:['icon']},
    otherA:{parent:'otherB'},otherB:{parent:'otherA'},
    ordinary:{parent:'',agents:['shared']}
  }};
  const snapshot = structuredClone(d);
  const freeze = value => { if (value && typeof value === 'object') { Object.values(value).forEach(freeze); Object.freeze(value); } };
  freeze(d);
  const expected = [
    {kind:'missing-parent',groupId:orphan,parentId:missing},
    {kind:'cycle',groupIds:['cycleA','cycleB']},
    {kind:'cycle',groupIds:['self']},
    {kind:'cycle',groupIds:['otherA','otherB']}
  ];
  assert.deepEqual(groupDiagnostics(d),expected);
  assert.deepEqual(groupDiagnostics(d),expected);
  const tree = sidebarTree(d), visited = [];
  const walk = node => { visited.push(node.id); node.children.forEach(walk); };
  tree.roots.forEach(walk);
  assert.equal(visited.length,Object.keys(d.groups).length);
  assert.deepEqual(new Set(visited),new Set(Object.keys(d.groups)));
  assert.deepEqual(tree.roots.map(root => root.id),[orphan,'self','ordinary','descendant','cycleA','otherA']);
  assert.deepEqual(searchOccurrences(d,'result analyst').map(hit => hit.groups),
    [['ordinary'],['descendant'],['cycleA']]);
  assert.deepEqual(searchOccurrences(d,'icon designer').map(hit => hit.groups),
    [[orphan,'orphanChild'],['self','follower']]);
  assert.deepEqual(tree.ungrouped,['loose']);
  assert.deepEqual(d,snapshot);
});

test('clipboard remaps long and conflicting IDs, isolates skills and omits outbound configuration',()=>{
  const d=structuredClone(taskflow);
  const id='a'.repeat(48);
  d.agents[id]={...d.agents['search-planner'],skills:{guide:'A'},resource_access:{notes:'write'}};
  d.groups['a'.repeat(43)+'-copy']={agents:[id]};
  d.channels.inbox={name:'Inbox',x:375,y:350,account:'demo'};
  d.connections.push({source:id,target:'inbox',recipient:'example',input:'data',output:'summary'});
  const clip=copyCards(d,[id,'inbox']);
  const [a,c]=pasteCards(d,clip);
  assert.equal(a.length,48);
  assert.ok(!Object.hasOwn(d.groups,a));
  assert.equal(d.channels[c].account,'');
  assert.equal(d.agents[a].resource_access,undefined);
  assert.deepEqual(d.connections.at(-1),{source:a,target:c,input:'data',output:'summary'});
  d.agents[a].skills.guide='B';
  assert.equal(d.agents[id].skills.guide,'A');
  const [other]=pasteCards(d,clip);
  assert.notEqual(a,other);
  assert.equal(d.agents[other].skills.guide,'A');
});

test('canvas bundles use ordered visible endpoints and retain every original route', () => {
  const d = {agents:{a:{x:15,y:50}, b:{x:15,y:400}, c:{x:550,y:40}, e:{x:550,y:450}},
    channels:{chat:{x:750,y:40}}, groups:{
      left:{agents:[]}, team:{parent:'left',agents:['a','b']}, right:{agents:['c','e']}},
    connections:[['a','c'],['b','e'],['c','a'],['a','b'],['b','a'],['chat','e'],['e','missing']]
      .map(([source,target]) => ({source,target}))};
  const original = structuredClone(d);
  const p = canvasProjection(d,new Set(['team','left','right']));
  assert.equal(p.endpoint('a'),p.departments.left.header);
  assert.equal(p.endpoint('chat'),d.channels.chat);
  assert.deepEqual(p.routes.map(route => route.indices),[[0,1],[2],[3,4],[5],[6]]);
  assert.deepEqual(p.routes.filter(route => route.internal).flatMap(route => route.indices),[3,4]);
  assert.deepEqual(p.departments.left.internal,[3,4]);
  assert.deepEqual(p.departments.team.internal,[3,4]);
  const partial = canvasProjection(d,new Set(['team']));
  assert.equal(partial.endpoint('a'),partial.departments.team.header);
  assert.deepEqual(partial.routes.map(route => route.indices),[[0],[1],[2],[3,4],[5],[6]]);
  const open = canvasProjection(d);
  assert.equal(open.routes.length,d.connections.length);
  assert.ok(open.routes.every(route => !route.internal));
  assert.deepEqual(d,original);
});

test('a shared card links each direct membership and follows only its first path when folding', () => {
  const d = structuredClone(nested);
  const id = 'evidence-reviewer';
  d.groups.sibling = {parent:'research',agents:[id],membership_only:[id]};
  const original = structuredClone(d);
  const p = canvasProjection(d);
  assert.deepEqual(p.owners.get(id),['research','analysis']);
  assert.deepEqual(p.links,['analysis','sibling','structure'].map(group => ({group,id})));
  assert.equal(Object.values(p.visible).filter(card => card === d.agents[id]).length,1);
  assert.deepEqual(p.departments.sibling.references,[id]);
  const other = canvasProjection(d,new Set(['sibling','structure']));
  assert.deepEqual(other.links,[{group:'analysis',id}]);
  assert.equal(other.visible[id],d.agents[id]);
  const hidden = canvasProjection(d,new Set(['analysis']));
  assert.equal(hidden.visible[id],undefined);
  assert.deepEqual(hidden.links,[]);
  assert.equal(hidden.endpoint(id),hidden.departments.analysis.header);
  assert.deepEqual(d,original);
});

test('canvas keyboard activation inspects a bundle, selects a single route or reveals a member', async () => {
  const {drawRoutes} = await import('./canvasRoutes.js');
  const d = structuredClone(nested);
  d.connections.push({...d.connections[0]});
  const p = canvasProjection(d);
  const bundle = {dataset:{indices:'0,2'}}, single = {dataset:{indices:'1'}};
  const link = {dataset:{memberLink:'evidence-reviewer'}};
  const layer = {querySelectorAll:selector => ({
    '[data-edge]':[bundle,single], '[data-membership]':[link],
    '[data-edge],[data-membership]':[bundle,single,link]
  })[selector]};
  const previous = globalThis.document;
  const actions = [];
  try {
    globalThis.document = {querySelector:() => layer};
    drawRoutes({d,p,visible:p.visible,selection:2,esc:String,
      choose:id => actions.push(['choose',id]), inspect:ids => actions.push(['inspect',ids]),
      activateTreeAgent:id => actions.push(['member',id])});
    assert.match(layer.innerHTML,/data-indices="0,2"[^>]*aria-pressed="true"/);
    assert.match(layer.innerHTML,/×2/);
    assert.equal(layer.innerHTML.match(/data-member-link="evidence-reviewer"/g).length,2);
    for (const [el,key] of [[bundle,'Enter'],[single,' '],[link,'Enter'],[bundle,'Escape']])
      el.onkeydown({key,preventDefault(){},stopPropagation(){}});
    assert.deepEqual(actions,[['inspect',[0,2]],['choose',1],['member','evidence-reviewer']]);
  } finally {
    if (previous === undefined) delete globalThis.document;
    else globalThis.document = previous;
  }
});

test('research handoffs keeps every team header clear of cards, references and other headers', () => {
  const d = example('research-handoffs');
  const p = canvasProjection(d), folded = canvasProjection(d,new Set(['research','illustration']));
  const occupied = Object.values(d.agents).map(card => ({...card,w:194,h:124}));
  for (const [id,{header,rect,references}] of Object.entries(p.departments)) {
    assert.deepEqual(folded.departments[id].header,header);
    assert.equal(header.y-header.h/2,rect.y-rect.h/2);
    const extra = references.length ? 34 : 0;
    const band = {...header,h:header.h+extra,y:header.y+extra/2};
    for (const other of occupied) {
      assert.ok(Math.abs(band.x-other.x) >= (band.w+other.w)/2 ||
        Math.abs(band.y-other.y) >= (band.h+other.h)/2,id+' overlaps '+other.name);
    }
    occupied.push({...band,name:id});
  }
  const parent = p.departments.visualization.rect, child = p.departments.structure.rect;
  assert.ok(Math.abs(parent.x-child.x)+child.w/2 <= parent.w/2);
  assert.ok(Math.abs(parent.y-child.y)+child.h/2 <= parent.h/2);
  assert.deepEqual(p.links.map(link => link.group),['analysis','structure']);
});
