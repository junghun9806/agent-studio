import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { bounds, camera, edgePath, nodes, removeNode, route, suggestedPath, zoomAt } from './graph.js';

const example = name => JSON.parse(readFileSync(new URL('../agent-designer/examples/'+name+'.json',import.meta.url)));
const taskflow = example('task-review');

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
  d.connections.push({source:'analyst',target:'reviewer'});
  d.custom = {keep:true};
  removeNode(d,'reviewer');
  assert.deepEqual(d.groups.review.agents,[]);
  assert.deepEqual(d.groups.review.membership_only,[]);
  assert.deepEqual(d.connections,[]);
  assert.deepEqual(d.resources,before.resources);
  assert.deepEqual(d.custom,{keep:true});
});
