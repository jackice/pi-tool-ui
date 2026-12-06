import assert from 'node:assert/strict';
import { resolve } from 'node:path';
import { setImmediate, setTimeout } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';

assert(process.argv[2] && globalThis.gc, '用 node --expose-gc 传入候选安装路径');
const { BashAnimation } = await import(pathToFileURL(resolve(process.argv[2], 'dist/integration/bash-animation.js')));

async function collect() {
  for (let i = 0; i < 3; i++) {
    await setImmediate();
    globalThis.gc();
  }
  return process.memoryUsage().heapUsed;
}

async function exercise(enabled) {
  const scheduler = new BashAnimation();
  const refs = [];
  let renders = 0;
  function start(id) {
    const fixture = { id, text: `output ${id}` };
    const draw = () => { assert.equal(fixture.id, id); renders++; return true; };
    refs.push(new WeakRef(draw));
    if (enabled) {
      scheduler.start(id);
      scheduler.attach(id, draw);
    }
  }
  function empty() {
    assert.equal(scheduler.cards.size, 0);
    assert.equal(scheduler.running.size, 0);
    assert.equal(scheduler.timer, undefined);
  }
  const samples = [await collect()];
  for (let batch = 0; batch < 5; batch++) {
    for (let i = 0; i < 200; i++) {
      const id = String(batch * 200 + i);
      start(id);
      scheduler.end(id);
      empty();
    }
    samples.push(await collect());
  }
  for (let i = 0; i < 20; i++) start(`parallel-${i}`);
  assert.equal(scheduler.cards.size, enabled ? 20 : 0);
  await setTimeout(145);
  assert(enabled ? renders >= 20 && renders % 20 === 0 : renders === 0);
  for (let i = 0; i < 20; i++) scheduler.end(`parallel-${i}`);
  empty();
  const rendersAtEnd = renders;
  await setTimeout(135);
  assert.equal(renders, rendersAtEnd);
  samples.push(await collect());
  const retainedCallbacks = refs.filter(ref => ref.deref() !== undefined).length;
  assert.equal(retainedCallbacks, 0);
  return { samples, retainedCallbacks, registered: scheduler.cards.size, lateCallbacks: renders - rendersAtEnd };
}

await exercise(false);
await exercise(true);
const baseline = await exercise(false);
const animated = await exercise(true);
console.log(JSON.stringify({ scope: 'packed scheduler, synthetic lifecycle without Pi history retention', sequential: 1000, parallel: 20, baseline, animated }));
