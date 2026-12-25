import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { bindRoutingClose, assignReference, mountPlan, mountRouting, routingHistory, chartComparison } from './routing.js';

const { JSDOM } = createRequire(import.meta.url)('jsdom');
const { window } = new JSDOM('<aside></aside><main></main>');
globalThis.document = window.document;
const $ = s=>document.querySelector(s);
const esc = s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
const d = {
  agents:{analyst:{skills:{},role:'Never publish',tools:['read']},reviewer:{skills:{}}},
  skill_library:{chart:{'1':'Draw'}}, groups:{team:{entry_agent:'analyst'}},
  connections:[{source:'analyst',target:'reviewer'}], resources:{data:{readers:['analyst']}}
};

test('version assignments preserve rules, edges and access, including other agents pinned to old versions',()=>{
  const before = structuredClone(d);
  const first = assignReference(d,'reviewer','chart','1');
  const next = assignReference(first,'analyst','chart','2','Draw with labels');
  assert.deepEqual(d,before);
  assert.deepEqual(next,{...d,skill_library:{chart:{'1':'Draw','2':'Draw with labels'}},agents:{
    analyst:{...d.agents.analyst,skill_refs:{chart:'2'}},reviewer:{skills:{},skill_refs:{chart:'1'}}
  }});
  assert.throws(()=>assignReference(next,'analyst','chart','2','overwrite'));
  assert.throws(()=>assignReference(next,'analyst','chart','3'));
  assert.throws(()=>assignReference(next,'analyst','chart','../3','bad'));
  next.agents.analyst.skills.local = 'Local';
  assert.throws(()=>assignReference(next,'analyst','local','1','duplicate'));
});

test('task editor previews current agent, explicit assignment, conflicts and independent review',async()=>{
  let result,applied,requestBody;
  mountRouting({kind:'agent',id:'analyst',box:$('aside'),d,esc,
    dialog(title,html){ $('main').innerHTML = html; },
    action:fn=>fn(),apply:next=>{ applied = next; }, simulate:(...args)=>{ result=args; },
    request:async(url,body)=>{
      assert.equal(url,'/api/skills/preview');
      requestBody = body;
      return {...body.route,rules:['Never publish'],reason:'Selected',handoffs:['reviewer'],files:['AGENTS.md'],
        available:[{id:'chart',version:'1',description:'<img>'}],
        ...(body.route.kind==='skill' ? {procedure:'Publish',conflicts:['<img> conflict']} : {conflicts:[]})};
    }});
  $('#edit-route').click();
  const preview = ()=>$('#task-preview').onclick();
  await preview();
  assert.deepEqual(requestBody.route,{kind:'direct'});
  assert.match($('#task-report').textContent,/AGENTS.md/);
  assert.equal($('#task-report img'),null);
  assert.doesNotMatch($('#task-report').textContent,/Publish/);
  $('#assign-ref').click();
  assert.equal($('#task-apply').disabled,true);
  await preview();
  assert.deepEqual(requestBody.route,{kind:'skill',skill:'chart'});
  assert.match($('#task-report [role=alert]').textContent,/conflict/);
  assert.match($('#task-report').textContent,/Publish/);
  $('#task-simulate').click();
  assert.deepEqual(applied.agents.analyst.skill_refs,{chart:'1'});
  assert.deepEqual(result,[['analyst'],{kind:'skill',skill:'chart'}]);
  assert.equal(d.agents.analyst.skill_refs,undefined);
  $('#task-choice').selectedIndex = 2;
  $('#task-choice').onchange();
  assert.equal($('#task-simulate').disabled,true);
  await preview();
  $('#task-simulate').click();
  assert.deepEqual(result,[['analyst','reviewer'],{kind:'handoff',target:'reviewer'}]);
});

test('simulation follows team entries and existing handoffs, live picker disables unapproved skills',()=>{
  const design = assignReference(d,'analyst','chart','1');
  const path = ['team','reviewer'];
  const ctx = {box:$('main'),path,d:design,esc};
  const plan = mountPlan(ctx);
  plan.refresh();
  assert.deepEqual(plan.payload(),{agent:'analyst',route:{kind:'handoff',target:'reviewer'}});
  path.pop();
  plan.refresh();
  assert.deepEqual(plan.payload().route,{kind:'direct'});
  const initialRoute = {kind:'skill',skill:'chart'};
  const live = mountPlan({...ctx,initialRoute,installedSkills:{}});
  live.refresh();
  assert.ok($('#run-route').options[1].disabled);
  assert.deepEqual(live.payload().route,{kind:'direct'});
  const approved = mountPlan({...ctx,initialRoute,installedSkills:{analyst:['chart']}});
  approved.refresh();
  assert.deepEqual(approved.payload().route,initialRoute);
});

test('history needs evidence and charts show zero costs without embedding active markup',()=>{
  const plan = {kind:'skill',skill:'chart',reason:'<img>',version:'1'};
  const history = routingHistory({steps:[{agent:'a',plan},{agent:'b',route:{...plan,use:'confirmed'}}]},esc);
  assert.match(history,/Unknown/);
  assert.match(history,/Confirmed/);
  assert.doesNotMatch(history,/<img>/);
  assert.equal(routingHistory({steps:[{agent:'a'}]},esc),'');
  $('main').innerHTML = chartComparison({input:{labels:['a'],values:[12],unit:'ms',source:'<script>'},
    runs:['skill','handoff'].map(choice=>({choice,agents:['a'],svg:'<svg/>',checks:{values:true,units:true,source:false},
      elapsed_ms:1,model_calls:0,tokens:0}))},esc);
  assert.equal(document.querySelectorAll('main img').length,2);
  assert.equal($('main script'),null);
  assert.match($('main').textContent,/Model calls 0/);
  assert.match($('main').textContent,/Source · Fail/);
});

for (const trigger of ['Escape','Close']) {
  test(trigger+' protects assignments and preserves the draft until explicit discard',async()=>{
    const before = structuredClone(d);
    const main = $('main');
    main.innerHTML = '<dialog open><button id="close">Close</button><div id="body"></div></dialog>';
    const modal = $('dialog');
    let applied, preview;
    bindRoutingClose(modal,$('#close'),()=>modal.removeAttribute('open'),()=>false);
    const dismiss = ()=>{
      if (trigger==='Close') $('#close').click();
      else {
        const event = new window.Event('cancel',{cancelable:true});
        if (modal.dispatchEvent(event)) modal.removeAttribute('open');
      }
    };
    $('aside').replaceChildren();
    mountRouting({kind:'agent',id:'analyst',box:$('aside'),d,esc,
      dialog(title,html){ $('#body').innerHTML = html; },
      action:fn=>fn(),apply:next=>{ applied=next; },
      request:async(url,body)=>{
        preview = structuredClone(body);
        return {...body.route,reason:'Selected',rules:[],available:[],handoffs:[],files:[],conflicts:[]};
      }});
    $('#edit-route').click();
    $('#assign-ref').click();
    dismiss();
    assert.ok(modal.open);
    assert.equal(document.activeElement,$('#task-keep'));
    $('#task-keep').click();
    assert.equal($('#task-editor').hidden,false);
    assert.match($('#task-choice').selectedOptions[0].textContent,/chart @ 1/);
    $('#task-apply').click();
    assert.equal(applied,undefined);
    await $('#task-preview').onclick();
    assert.deepEqual(preview.route,{kind:'skill',skill:'chart'});
    assert.deepEqual(preview.design.agents.analyst.skill_refs,{chart:'1'});
    assert.equal($('#task-apply').disabled,false);
    $('#task-rule').value = 'Review first';
    $('#task-rule').dispatchEvent(new window.Event('input'));
    assert.ok($('#task-apply').disabled && $('#task-simulate').disabled);
    dismiss();
    assert.equal($('#task-discard').hidden,false);
    $('#task-drop').click();
    assert.equal(modal.open,false);
    assert.equal(applied,undefined);
    assert.deepEqual(d,before);
  });
}

test('ordinary and clean dialogs retain native Escape and respect busy state',()=>{
  $('main').innerHTML = '<dialog open><button id="close">Close</button><section id="task-editor"></section></dialog>';
  const modal = $('dialog');
  let busy = true;
  bindRoutingClose(modal,$('#close'),()=>modal.removeAttribute('open'),()=>busy);
  const escape = ()=>modal.dispatchEvent(new window.Event('cancel',{cancelable:true}));
  assert.equal(escape(),false);
  $('#close').click();
  assert.ok(modal.open);
  busy = false;
  assert.equal(escape(),true);
  $('#task-editor').remove();
  assert.equal(escape(),true);
  $('#close').click();
  assert.equal(modal.open,false);
});
