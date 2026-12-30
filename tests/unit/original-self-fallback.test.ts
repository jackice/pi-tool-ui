import { describe, expect, test } from 'vitest';
import { Box } from '@earendil-works/pi-tui';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createBashFactory } from '../../src/renderers/bash.js';
import { createReadFactory } from '../../src/renderers/read.js';
import { createWriteFactory } from '../../src/renderers/write.js';

const theme = { fg: (_token: string, text: string) => text, bg: (_token: string, text: string) => text } as never;
const options = { isPartial: false, expanded: false };
class Text {
  constructor(public text: string) {}
  render(width: number) { return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width))); }
}
const deps = {
  Text, Container: class { render() { return []; } }, Box,
  highlightCode: () => [], getLanguageFromPath: () => undefined,
};

function config(layout: 'omp' = 'omp') {
  const value = structuredClone(DEFAULT_CONFIG);
  value.enabled = true;
  Object.assign(value.tools.bash, { enabled: true, layout });
  Object.assign(value.tools.read, { enabled: true, layout });
  Object.assign(value.tools.write, { enabled: true, layout });
  return value;
}

const imageResult = { content: [{ type: 'image', data: 'AA==', mimeType: 'image/png' }], details: {} };
const calls: number[] = [];
const originalSelf = {
  renderShell: 'self' as const,
  renderResult: (_result: unknown, _options: unknown, _theme: unknown, context: { outputPad?: number }) => {
    calls.push(context.outputPad ?? -1);
    return { render: (width: number) => [`native:${width}`] };
  },
};

describe('original self fallback stays unwrapped', () => {
  test('Read image recovery receives full width and no owned padding', () => {
    calls.length = 0;
    const patch = createReadFactory(() => config(), deps as never)(originalSelf as never);
    const component = patch.renderResult!(imageResult, options, theme, { state: {}, args: { path: 'a.png' }, toolCallId: 'x' }) as { render: (w: number) => readonly string[] };
    const rows = component.render(80);
    expect(rows[0]).not.toMatch(/^ /);
    expect(rows[0]).toContain('native:80');
  });

  test('Bash unsupported content fallback receives full width and no owned padding', () => {
    calls.length = 0;
    const patch = createBashFactory(() => config(), deps as never)(originalSelf as never);
    const component = patch.renderResult!(imageResult, options, theme, { state: {}, args: { command: 'x' }, toolCallId: 'x' }) as { render: (w: number) => readonly string[] };
    const rows = component.render(80);
    expect(rows[0]).not.toMatch(/^ /);
    expect(rows[0]).toContain('native:80');
  });

  test('Write unsupported content fallback receives full width and no owned padding', () => {
    calls.length = 0;
    const patch = createWriteFactory(() => config(), deps as never)(originalSelf as never);
    const component = patch.renderResult!(imageResult, options, theme, { state: {}, args: { path: 'a.txt', content: 'x' }, argsComplete: true, toolCallId: 'x' }) as { render: (w: number) => readonly string[] };
    const rows = component.render(80);
    expect(rows[0]).not.toMatch(/^ /);
    expect(rows[0]).toContain('native:80');
  });

  test('Read compact image renderCall isolates native renderCall failures', () => {
    const patch = createReadFactory(() => config(), deps as never)({
      renderShell: 'self' as const,
      renderCall: () => { throw new Error('native call failed'); },
    } as never);
    let call: { render: (w: number) => readonly string[] } | undefined;
    expect(() => {
      call = patch.renderCall!({ path: 'image.png' }, theme, { state: {}, outputPad: 1, isPartial: false, isError: false }) as { render: (w: number) => readonly string[] };
    }).not.toThrow();
    expect(call!.render(80).join('\n')).toContain('read image.png');
  });
});
