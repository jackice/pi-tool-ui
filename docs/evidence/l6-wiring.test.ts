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
    const deps = { highlightCode: () => [], getLanguageFromPath: () => 'ts', Container: class { render() { return []; } } as never };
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
