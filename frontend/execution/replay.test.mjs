import assert from 'node:assert/strict';
import test from 'node:test';
import {createReplay} from './replay.js';

const batch = (...seqs) => ({
  schema:1, kind:'job', id:'A', version:2, status:'running', team:null,
  events:seqs.map(seq => ({seq, type:'step', basis:'observed', agent:'worker'})),
});

test('merges overlapping pages once, follows live, preserves a paused prefix', () => {
  const cursors = [];
  const replay = createReplay(() => cursors.push(replay.cursor));
  const first = batch(1,2);
  replay.merge(first);
  replay.merge(batch(1,2));
  replay.merge(batch(2,3,3));
  replay.pause();
  replay.merge(batch(4));
  replay.merge({...batch(5), id:'B'});
  replay.merge({...batch(), status:'succeeded'});
  assert.deepEqual(cursors,[2,3,3,3,3]);
  assert.deepEqual(replay.record.events,batch(1,2,3,4).events);
  assert.equal(replay.record.status,'succeeded');
  assert.equal(first.events.length,2);
  assert.equal(replay.following,false);
  replay.live();
  assert.equal(replay.cursor,4);
  assert.equal(replay.following,true);
});

test('step and seek clamp to the contiguous history, including an empty team snapshot', () => {
  const replay = createReplay(() => {});
  replay.merge(batch());
  replay.play();
  assert.equal(replay.playing,false);
  replay.merge(batch(1,3));
  assert.equal(replay.cursor,1);
  replay.step(-5);
  replay.merge(batch(2,3));
  assert.equal(replay.cursor,0);
  replay.seek(99);
  replay.step(-1);
  assert.equal(replay.cursor,2);
  replay.seek(-1);
  assert.equal(replay.cursor,0);
});

test('playback restarts at zero, changes speed, catches up and cancels timers', t => {
  const timers = new Map();
  t.mock.method(globalThis,'setInterval',(tick,ms) => { timers.set(tick,ms); return tick; });
  t.mock.method(globalThis,'clearInterval',tick => timers.delete(tick));
  const tick = () => [...timers.keys()][0]();
  let changes = 0;
  const replay = createReplay(() => changes++);
  replay.merge(batch(1,2));
  replay.play();
  replay.play();
  assert.equal(replay.cursor,0);
  assert.equal(replay.playing,true);
  assert.deepEqual([...timers.values()],[1000]);
  tick();
  replay.speed(2);
  replay.speed(-1);
  assert.deepEqual([...timers.values()],[500]);
  replay.merge(batch(3));
  assert.equal(replay.cursor,1);
  tick();
  tick();
  assert.equal(replay.cursor,3);
  assert.equal(replay.playing,false);
  assert.equal(timers.size,0);
  replay.play();
  replay.seek(1);
  assert.equal(timers.size,0);
  replay.play();
  const before = changes;
  replay.destroy();
  replay.merge(batch(4));
  replay.play();
  assert.equal(changes,before);
  assert.equal(timers.size,0);
});
