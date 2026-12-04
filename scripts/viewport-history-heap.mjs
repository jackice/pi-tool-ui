import { writeFileSync } from 'node:fs';

import { DEFAULT_CONFIG } from '../dist/config.js';
import { createWriteFactory } from '../dist/renderers/write.js';

const CALLS = Number(process.env.PI_HEAP_CALLS ?? '1000');
const WIDTH = 80;
const content = Array.from({ length: 100 }, (_, index) => `line ${index + 1} const value = ${index + 1};`).join('\n');

const theme = { fg: (_token, text) => text, bold: (text) => text, name: 'heap', appearance: 'dark', colors: {} };
class Text {
  constructor(text) {
    this.text = text;
  }
  render(width) {
    return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width)));
  }
}
class Container {
  render() {
    return [];
  }
}
const deps = { highlightCode: () => [], getLanguageFromPath: () => 'typescript', Text, Container };

function gc() {
  if (global.gc) {
    global.gc();
    global.gc();
  }
  return process.memoryUsage();
}

function run(stable) {
  const config = structuredClone(DEFAULT_CONFIG);
  config.enabled = true;
  Object.assign(config.tools.write, { enabled: true, layout: 'omp', stableStreamingViewport: stable, streamingViewportRows: 12 });
  const patch = createWriteFactory(() => config, deps)({ renderResult: () => undefined });
  const before = gc();
  const retained = [];
  for (let index = 0; index < CALLS; index++) {
    const context = { state: {}, args: { path: `src/file-${index}.ts`, content }, toolCallId: `call-${index}`, argsComplete: false, isPartial: true, isError: false };
    const call = patch.renderCall(context.args, theme, context);
    call.render(WIDTH);
    const partial = patch.renderResult(
      { content: [{ type: 'text', text: 'ok' }], details: {} },
      { isPartial: true, expanded: false },
      theme,
      context,
    );
    partial.render(WIDTH);
    context.argsComplete = true;
    const final = patch.renderResult(
      { content: [{ type: 'text', text: 'Successfully wrote' }], details: {} },
      { isPartial: false, expanded: false },
      theme,
      context,
    );
    final.render(WIDTH);
    retained.push({ state: context.state, view: final });
  }
  const after = gc();
  return {
    calls: retained.length,
    heapDeltaMiB: (after.heapUsed - before.heapUsed) / 1048576,
    rssDeltaMiB: (after.rss - before.rss) / 1048576,
    stateKeys: Object.keys(retained[0].state).length,
    retained: retained.length,
  };
}

const report = { calls: CALLS, width: WIDTH, groups: {} };
for (const stable of [false, true]) {
  report.groups[stable ? 'stable' : 'legacy'] = run(stable);
}
report.featureDeltaMiB = report.groups.stable.heapDeltaMiB - report.groups.legacy.heapDeltaMiB;
report.budgetMiB = 2;
report.passed = Math.abs(report.featureDeltaMiB) <= 2;
writeFileSync('docs/evidence/viewport-history-heap.json', JSON.stringify(report, null, 2) + '\n');
console.log(JSON.stringify(report, null, 2));
if (!report.passed) process.exitCode = 1;
