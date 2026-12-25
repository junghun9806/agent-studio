import assert from 'node:assert/strict';
import test from 'node:test';
import {deliveryLabel, rehearsal, traceWidth} from './fact-trace.js';

for (const [run, expected, first, value] of [
  [1,'failed',2,1200], [2,'empty',2,960], [3,'unit',1,960],
  [4,'valid',0,1200], [5,'unknown',2,1200]
]) {
  test(`R${run} · ${expected}`, () => {
    const data = rehearsal(run);
    const original = structuredClone(data);
    const {cause, hop, last, pairs} = traceWidth(data);
    assert.deepEqual([cause,hop,last], [expected,first,value]);
    assert.equal(pairs[1].status, run === 1 ? 'failed' : 'delivered');
    assert.deepEqual(data, original);
  });
}

test('unrelated records cannot fill missing input even when reordered', () => {
  const data = rehearsal(5);
  const input = data.records.find(r => r.side === 'input');
  data.records.push({...input,hop:2,run:4}, {...input,hop:2,sample:'S8'});
  data.records.reverse();
  assert.equal(traceWidth(data).cause, 'unknown');
});

test('missing or ambiguous delivery telemetry leaves cause unknown', () => {
  const data = rehearsal(1);
  const delivery = data.records.pop();
  assert.equal(traceWidth(data).cause, 'unknown');
  data.records.push(delivery, {...delivery,status:'delivered'});
  assert.equal(traceWidth(data).cause, 'unknown');
});

test('failed delivery conflicts with one or more recipient records', () => {
  const data = rehearsal(1);
  const input = {...data.records.find(r => r.side === 'input'),hop:2};
  assert.equal(traceWidth(data).pairs[1].inputCount, 0);
  for (const record of [input, {...input,width:null}]) {
    data.records.push(record);
    const trace = traceWidth(data);
    assert.equal(trace.cause, 'unknown');
    assert.equal(deliveryLabel(trace.pairs[1].status,false), 'Delivery unknown');
  }
  assert.equal(traceWidth(data).pairs[1].inputCount, 2);
});

test('only confirmed statuses render as delivered or failed', () => {
  const data = rehearsal(1);
  const label = ko => deliveryLabel(traceWidth(data).pairs[1].status,ko);
  assert.equal(label(false), 'Delivery failed');
  const record = data.records.pop();
  assert.equal(label(false), 'Delivery unknown');
  data.records.push({...record,status:'delivered'});
  assert.equal(label(true), '전송 완료');
  data.records.push(record);
  assert.equal(label(false), 'Delivery unknown');
  assert.equal(label(true), '전송 여부 불명');
});
