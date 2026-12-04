import { performance } from 'node:perf_hooks';
import { writeFileSync } from 'node:fs';

import { Box } from '@earendil-works/pi-tui';

import { DEFAULT_CONFIG } from '../dist/config.js';
import { createBashFactory } from '../dist/renderers/bash.js';
import { createWriteFactory } from '../dist/renderers/write.js';

const WIDTH = 80;
const SAMPLES = 100;
const ROUNDS = 3;

const theme = { fg: (_token, text) => text, bg: (_token, text) => text, bold: (text) => text, name: 'cf', appearance: 'dark', colors: {} };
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
const writeDeps = { Box, highlightCode: () => [], getLanguageFromPath: () => 'typescript', Text, Container };
const bashDeps = { Box, highlightCode: () => [], Text };

function summarize(samples) {
  const sorted = [...samples].sort((left, right) => left - right);
  const at = (rank) => sorted[Math.max(0, Math.ceil(rank * sorted.length) - 1)] ?? 0;
  return { count: sorted.length, p50: at(0.5), p95: at(0.95), max: sorted.at(-1) ?? 0 };
}

function factory(tool, cardFirst) {
  const config = structuredClone(DEFAULT_CONFIG);
  config.enabled = true;
  Object.assign(config.tools[tool], { enabled: true, layout: 'omp', cardFirst });
  return tool === 'write'
    ? createWriteFactory(() => config, writeDeps)({ renderResult: () => undefined })
    : createBashFactory(() => config, bashDeps)({ renderResult: () => undefined });
}

function run(tool, cardFirst) {
  const patch = factory(tool, cardFirst);
  const args = tool === 'write' ? { path: 'src/cf.ts' } : { command: 'printf ok' };
  const cold = [];
  const hot = [];
  for (let index = 0; index < SAMPLES; index++) {
    const context = { state: {}, args, toolCallId: `cf-${index}`, argsComplete: false, isPartial: true, isError: false };
    const started = performance.now();
    const component = patch.renderCall(args, theme, context);
    component.render(WIDTH);
    cold.push(performance.now() - started);
    const warm = performance.now();
    component.render(WIDTH);
    hot.push(performance.now() - warm);
  }
  return { cold: summarize(cold), hot: summarize(hot), firstCold: cold[0] ?? 0 };
}

const groups = {};
for (const tool of ['write', 'bash']) {
  for (const cardFirst of [false, true]) {
    const key = `${tool}-${cardFirst ? 'on' : 'off'}`;
    const rounds = [];
    for (let round = 0; round < ROUNDS; round++) rounds.push(run(tool, cardFirst));
    groups[key] = rounds;
  }
}
const median = (values) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)] ?? 0;
const report = { width: WIDTH, samples: SAMPLES, rounds: ROUNDS, node: process.version, groups, summary: {} };
for (const tool of ['write', 'bash']) {
  const on = groups[`${tool}-on`];
  const off = groups[`${tool}-off`];
  const warm = (rounds) => median(rounds.slice(1).map((round) => round.cold.p95));
  const onWarm = warm(on);
  const offWarm = warm(off);
  const onHot = median(on.map((round) => round.hot.p95));
  const offHot = median(off.map((round) => round.hot.p95));
  report.summary[tool] = {
    compact: true,
    coldFirstOn: on[0]?.firstCold ?? 0,
    coldFirstOff: off[0]?.firstCold ?? 0,
    coldFirstRoundsOn: on.map((round) => round.firstCold),
    coldFirstRoundsOff: off.map((round) => round.firstCold),
    warmFirstP95On: onWarm,
    warmFirstP95Off: offWarm,
    hotP95On: onHot,
    hotP95Off: offHot,
    coldFirstWithin20ms: (on[0]?.firstCold ?? 0) <= 20,
    warmFirstWithin15ms: onWarm <= 15,
    hotRelative: onHot <= offHot + Math.max(offHot * 0.1, 0.2),
  };
}
report.passed = Object.values(report.summary).every((item) => item.coldFirstWithin20ms && item.warmFirstWithin15ms && item.hotRelative);
writeFileSync('docs/evidence/card-first-bench.json', JSON.stringify(report, null, 2) + '\n');
console.log(JSON.stringify(report.summary, null, 2));
if (!report.passed) process.exitCode = 1;
