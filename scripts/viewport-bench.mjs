import { performance } from 'node:perf_hooks';
import { writeFileSync } from 'node:fs';

import { highlightCode, initTheme } from '@earendil-works/pi-coding-agent';

import { DEFAULT_CONFIG } from '../dist/config.js';
import { createWriteFactory } from '../dist/renderers/write.js';

const WIDTH = 80;
const UPDATES = 1000;
const ROUNDS = 3;

const content = Array.from({ length: 100 }, (_, index) => {
  const number = index + 1;
  return index % 7 === 0 ? `line ${number} ${'x'.repeat(120)}` : `line ${number} const value = ${number};`;
}).join('\n');

function snapshots() {
  const values = [];
  let cursor = 0;
  for (let index = 0; values.length < UPDATES && cursor < content.length; index++) {
    cursor = Math.min(content.length, cursor + 1 + (index % 8));
    values.push(content.slice(0, cursor));
  }
  return values;
}

const theme = { fg: (_token, text) => text, bold: (text) => text, name: 'bench', appearance: 'dark', colors: {} };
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
try {
  initTheme('dark');
} catch {
  // 主题初始化失败时仍可测量布局路径。
}
const deps = { highlightCode: (code, language) => highlightCode(code, language), getLanguageFromPath: () => 'typescript', Text, Container };

function summarize(samples) {
  const sorted = [...samples].sort((left, right) => left - right);
  const at = (rank) => sorted[Math.max(0, Math.ceil(rank * sorted.length) - 1)] ?? 0;
  return { count: sorted.length, p50: at(0.5), p95: at(0.95), max: sorted.at(-1) ?? 0 };
}

function run(stable) {
  const config = structuredClone(DEFAULT_CONFIG);
  config.enabled = true;
  Object.assign(config.tools.write, { enabled: true, layout: 'omp', stableStreamingViewport: stable, streamingViewportRows: 12 });
  const patch = createWriteFactory(() => config, deps)({ renderResult: () => undefined });
  const state = {};
  const context = { state, args: {}, toolCallId: 'bench', argsComplete: false, isPartial: true, isError: false };
  const samples = [];
  const heights = [];
  for (const value of snapshots()) {
    context.args = { path: 'src/bench.ts', content: value };
    const started = performance.now();
    const call = patch.renderCall(context.args, theme, context);
    call.render(WIDTH);
    const gate = patch.renderResult(
      { content: [{ type: 'text', text: 'ok' }], details: {} },
      { isPartial: true, expanded: false },
      theme,
      context,
    );
    const rows = gate.render(WIDTH);
    samples.push(performance.now() - started);
    if (rows.length > 0) heights.push(rows.length);
  }
  return { stream: summarize(samples), heights: { count: heights.length, max: Math.max(...heights), distinct: [...new Set(heights)].sort((a, b) => a - b) } };
}

const groups = {};
for (const stable of [false, true]) {
  const rounds = [];
  for (let round = 0; round < ROUNDS; round++) rounds.push(run(stable));
  groups[stable ? 'stable' : 'legacy'] = rounds;
}
const median = (values) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)] ?? 0;
const result = {
  node: process.version,
  pi_ui: '0.9.2-candidate',
  highlighter: 'host highlightCode',
  width: WIDTH,
  updates: UPDATES,
  rounds: ROUNDS,
  groups,
  summary: {
    legacy: { streamP95: median(groups.legacy.map((round) => round.stream.p95)) },
    stable: { streamP95: median(groups.stable.map((round) => round.stream.p95)) },
  },
};
writeFileSync('docs/evidence/write-viewport-bench.json', JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify({ summary: result.summary, stableHeights: groups.stable[0].heights, legacyHeights: groups.legacy[0].heights }, null, 2));
