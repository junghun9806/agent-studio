import assert from 'node:assert/strict';
import test from 'node:test';
import { checkParent, membershipPreview, moveMember, removalPreview, reviewGroups } from './organization.js';

const design = {
  agents:{a:{},b:{}},
  groups:{
    old:{parent:'',agents:[]},
    team:{parent:'old',agents:[]},
    member:{parent:'team',agents:['a'],entry_agent:'a'},
    peer:{parent:'',agents:['a'],membership_only:['a']},
    target:{parent:'',agents:[]}
  },
  connections:[{source:'a',target:'b'}],
  resources:{data:{owner:'old',readers:[]},private:{owner:'peer',readers:[]}}
};
const snapshot=structuredClone(design);
async function analyze(url,d) {
  assert.equal(url,'/api/designs/analyze');
  const allowed=d.groups.member.agents.includes('a') && d.groups.team.parent==='old';
  const denied={data:{mode:'none'},private:{mode:'none'}};
  return {resource_access:{a:{...denied,data:{mode:allowed?'write':'none'}},b:denied}};
}

test('descendant rejection identifies the exact existing parent chain and terminates on broken drafts',()=>{
  assert.throws(()=>checkParent(design.groups,'old','member'),/member → team → old/);
  assert.throws(()=>checkParent(design.groups,'old','old'),/Blocked/);
  assert.throws(()=>checkParent({a:{parent:'b'},b:{parent:'a'}},'x','a'),/a → b → a/);
  checkParent(design.groups,'team','target');
});

test('preview reparent and cancel with inherited membership and resource changes',async()=>{
  const next=structuredClone(design);
  next.groups.team.parent='target';
  assert.equal(await reviewGroups(design,next,analyze,text=>{
    assert.match(text,/team · Parent group · old → target/);
    assert.match(text,/a · Access groups · member, old, team → member, target, team/);
    assert.match(text,/a · data · write → none/);
    return false;
  }),false);
  assert.deepEqual(design,snapshot);
  assert.deepEqual(next.connections,design.connections);
  await assert.rejects(reviewGroups(design,next,async()=>{throw Error('invalid');},assert.fail),/invalid/);
});

test('move preserves other memberships, stable IDs and explicit connections',async()=>{
  const next=moveMember(design,'a','member','target');
  assert.deepEqual(next.groups.target.membership_only,['a']);
  assert.deepEqual(next.groups.peer,design.groups.peer);
  assert.deepEqual(next.agents,design.agents);
  assert.deepEqual(next.connections,design.connections);
  assert.equal(next.groups.member.entry_agent,undefined);
  assert.equal(await reviewGroups(design,next,analyze,text=>{
    assert.match(text,/Team entry removed · member → a/);
    assert.match(text,/target \(Membership only\)/);
    return true;
  }),true);
  assert.throws(()=>moveMember(design,'a','member','peer'));
  const removed=moveMember(design,'a','peer','');
  assert.deepEqual(removed.groups.peer.membership_only,[]);
  assert.deepEqual(removed.groups.member,design.groups.member);
  assert.deepEqual(design,snapshot);
});

test('delete preview lists routes and in-scope resources while respecting inheritance boundaries',()=>{
  const text=removalPreview(design,['a']);
  assert.match(text,/a → b/);
  assert.match(text,/data/);
  assert.doesNotMatch(text,/private/);
  assert.match(text,/OpenClaw unregistration requires separate review/);
  const blocked=structuredClone(design);
  blocked.groups.team.inherit_access=false;
  assert.doesNotMatch(removalPreview(blocked,['a']),/data/);
  assert.match(membershipPreview(design,'target',['a']),/access stay unchanged/);
});

test('same-mode changes in the source of permission remain visible',async()=>{
  const next=structuredClone(design);
  next.groups.team.parent='target';
  const analyzeSource=async(url,d)=>{
    const report=await analyze(url,d);
    report.resource_access.a.data={mode:'read',source:d===next?'Published to Target':'Old default'};
    return report;
  };
  assert.equal(await reviewGroups(design,next,analyzeSource,text=>{
    assert.match(text,/read → read · "Old default" → "Published to Target"/);
    return false;
  }),false);
});
