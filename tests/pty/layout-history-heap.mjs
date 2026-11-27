import { pathToFileURL } from 'node:url';
const root = process.argv[2];
const layout = process.argv[3] === 'omp' ? 'omp' : 'legacy';
const load = (p) => import(pathToFileURL(`${root}/dist/${p}`).href);
const { BashView } = await load('views/bash.js');
const { ReadView } = await load('views/read.js');
const { WriteView } = await load('views/write.js');
const { EditView } = await load('views/edit.js');
const { plainTheme } = await load('core/theme.js');
const theme = plainTheme();
const lines = Array.from({ length: 100 }, (_, i) => `line ${i + 1}`);
function gc() { if (global.gc) { global.gc(); global.gc(); } return process.memoryUsage(); }
const before = gc();
const views = [];
for (let i = 0; i < 1000; i++) {
  const common = i % 4;
  if (common === 0) views.push(new BashView(theme, { model: { status: 'success', command: 'x', output: lines.join('\n'), durationMs: 1 }, expanded: false, config: { layout } }));
  else if (common === 1) views.push(new ReadView(theme, { model: { status: 'success', path: 'a.ts', source: 'native', contentKind: 'code', lines: lines.map((text, n) => ({ text, number: n + 1 })) }, expanded: false, config: { layout } }));
  else if (common === 2) views.push(new WriteView(theme, { model: { status: 'success', path: 'a.ts', content: lines.join('\n'), argsComplete: true, lineCount: 100 }, expanded: false, config: { layout } }));
  else views.push(new EditView(theme, { model: { status: 'success', files: [{ path: 'a.ts', operation: 'update', status: 'success', additions: 1, deletions: 1, hunks: [] }] }, layout }));
}
for (const view of views) view.render(80);
const after = gc();
console.log(JSON.stringify({ layout, heapMiB: (after.heapUsed - before.heapUsed) / 1048576, rssMiB: (after.rss - before.rss) / 1048576, views: views.length }));
