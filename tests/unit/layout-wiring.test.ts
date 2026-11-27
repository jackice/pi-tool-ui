import { describe, expect, test } from 'vitest';
import { DEFAULT_CONFIG } from '../../src/config.js';
import { createBashFactory } from '../../src/renderers/bash.js';
import { createReadFactory } from '../../src/renderers/read.js';
import { createWriteFactory } from '../../src/renderers/write.js';

const theme = { fg: (_token: string, text: string) => text, bold: (text: string) => text, name: 'x', appearance: 'dark', colors: {} } as never;
const options = { isPartial: false, expanded: false };
const result = { content: [{ type: 'text', text: 'ok' }], details: {} };

describe('layout wiring against candidate tarball', () => {
  test('bash omp shows command and output divider', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.bash, { enabled: true, layout: 'omp' });
    const patch = createBashFactory(() => config)({ renderResult: () => undefined });
    const view = patch.renderResult!(result, options, theme, { state: {}, args: { command: 'pnpm test' }, toolCallId: 'x', isError: false }) as { render: (w: number) => string[] };
    const text = view.render(40).join('\n');
    expect(text).not.toContain('Bash');
    expect(text).toContain('$ pnpm test');
    expect(text).toContain('Output');
  });

  test('read omp moves path into header', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    Object.assign(config.tools.read, { enabled: true, layout: 'omp' });
    const deps = { highlightCode: () => [], getLanguageFromPath: () => 'ts', Container: class { render() { return []; } } as never, Text: class { constructor(public text: string) {} render() { return [this.text]; } } };
    const patch = createReadFactory(() => config, deps)({ renderResult: () => undefined });
    const readResult = { content: [{ type: 'text', text: 'x' }], details: { path: 'a.ts', lines: ['x'] } };
    const view = patch.renderResult!(readResult, options, theme, { state: {}, args: { path: 'a.ts' }, toolCallId: 'x', isError: false }) as { render: (w: number) => string[] };
    expect(view.render(60)[0]).toContain('a.ts');
  });

  test('write omp shows path and line count in header', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    Object.assign(config.tools.write, { enabled: true, layout: 'omp' });
    const deps = { highlightCode: () => [], getLanguageFromPath: () => undefined, Text: class { constructor(public text: string) {} render() { return [this.text]; } }, Container: class { render() { return []; } } };
    const patch = createWriteFactory(() => config, deps as never)({ renderResult: () => undefined });
    const view = patch.renderResult!(result, options, theme, { state: {}, args: { path: 'a.ts', content: 'x' }, toolCallId: 'x', argsComplete: true, isError: false }) as { render: (w: number) => string[] };
    const text = view.render(60).join('\n');
    expect(text).toContain('Write');
    expect(text).toContain('a.ts');
  });
});

describe('Read/Write omp pair visibility', () => {
  const plain = { fg: (_token: string, text: string) => text, bold: (text: string) => text } as never;
  class Text {
    constructor(public text: string) {}
    render(width: number) { return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width))); }
  }
  const readDeps = { highlightCode: () => [], getLanguageFromPath: () => 'ts', Container: class { render() { return []; } } as never, Text };
  const writeDeps = { highlightCode: () => [], getLanguageFromPath: () => undefined, Text, Container: class { render() { return []; } } };

  test('Read call shows path before result and hides after', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    Object.assign(config.tools.read, { enabled: true, layout: 'omp' });
    const patch = createReadFactory(() => config, readDeps as never)({ renderResult: () => undefined });
    const ctx = { state: {}, args: { path: 'a.ts' }, toolCallId: 'x', isError: false };
    const call = patch.renderCall!({ path: 'a.ts' }, plain, ctx) as { render: (w: number) => string[] };
    expect(call.render(40).join('\n')).toContain('a.ts');
    const gate = patch.renderResult!({ content: [{ type: 'text', text: 'x' }], details: { path: 'a.ts', lines: ['x'] } }, { isPartial: false, expanded: false }, plain, ctx) as { render: (w: number) => string[] };
    expect(call.render(40)).toEqual([]);
    expect(gate.render(40).join('\n')).toContain('a.ts');
  });

  test('Write keeps preview after argsComplete and hides after result', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    Object.assign(config.tools.write, { enabled: true, layout: 'omp' });
    const patch = createWriteFactory(() => config, writeDeps as never)({ renderResult: () => undefined });
    const ctx = { state: {}, args: { path: 'a.ts', content: 'one\ntwo' }, toolCallId: 'x', argsComplete: true, isPartial: true, isError: false };
    const call = patch.renderCall!({ path: 'a.ts', content: 'one\ntwo' }, plain, ctx) as { render: (w: number) => string[] };
    expect(call.render(40).join('\n')).toContain('two');
    const gate = patch.renderResult!({ content: [{ type: 'text', text: 'ok' }], details: {} }, { isPartial: false, expanded: false }, plain, { ...ctx, argsComplete: true }) as { render: (w: number) => string[] };
    expect(call.render(40)).toEqual([]);
    expect(gate.render(40).join('\n')).toContain('Write');
  });

  test('Read omp keeps the Hashline path in the frame header', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    Object.assign(config.tools.read, { enabled: true, layout: 'omp' });
    const patch = createReadFactory(() => config, readDeps as never)({ renderResult: () => undefined });
    const ctx = { state: {}, args: { path: '/repo/article.html' }, toolCallId: 'x', isError: false };
    const gate = patch.renderResult!(
      { content: [{ type: 'text', text: '[/repo/article.html#5CD2]\n39:<p>hello</p>' }], details: {} },
      { isPartial: false, expanded: false },
      plain,
      ctx,
    ) as { render: (w: number) => string[] };
    const top = gate.render(80)[0] ?? '';
    expect(top).toContain('Read');
    expect(top).toContain('/repo/article.html');
  });

});

  