import { describe, expect, test } from 'vitest';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createReadFactory } from '../../src/renderers/read.js';
import { createWriteFactory } from '../../src/renderers/write.js';

const theme = {
  fg: (_token: string, text: string) => text,
  bg: (_token: string, text: string) => text,
  bold: (text: string) => text,
  name: 'x',
  appearance: 'dark',
  colors: { text: 'white' },
} as never;
const options = { isPartial: false, expanded: false };

class Text {
  constructor(public text: string) {}
  render(width: number) {
    return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width)));
  }
}

const deps = {
  highlightCode: () => [],
  getLanguageFromPath: () => undefined,
  Text: Text as never,
  Container: class { render() { return []; } } as never,
};

describe('非 compact 已接管 renderer 的原生回退异常隔离', () => {
  test('Read 图片路径的原生 renderResult 抛错时不冒泡', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.read, { enabled: true, layout: 'legacy' as const });
    const patch = createReadFactory(() => config, deps)({
      renderCall: () => { throw new Error('native call failed'); },
      renderResult: () => { throw new Error('native result failed'); },
    });
    const context = { state: {}, args: { path: 'a.png' }, toolCallId: 'x', isError: false };
    const image = { content: [{ type: 'image', data: 'AA==', mimeType: 'image/png' }], details: {} };
    let component: { render: (w: number) => readonly string[] } | undefined;
    expect(() => {
      component = patch.renderResult!(image, options, theme, context) as { render: (w: number) => readonly string[] };
    }).not.toThrow();
    expect(() => component!.render(80)).not.toThrow();
    expect(component!.render(80).join('\n')).toContain('Read');
  });

  test('Read 主路径异常时回退原生并隔离原生抛错', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.read, { enabled: true, layout: 'legacy' as const });
    const patch = createReadFactory(() => config, deps)({
      renderResult: () => { throw new Error('native result failed'); },
    });
    const result = {
      content: [{ type: 'text', text: 'fallback body' }],
      get details(): unknown { throw new Error('details failure'); },
    };
    const context = { state: {}, args: { path: 'notes.txt' }, toolCallId: 'x', isError: false };
    let component: { render: (w: number) => readonly string[] } | undefined;
    expect(() => {
      component = patch.renderResult!(result, options, theme, context) as { render: (w: number) => readonly string[] };
    }).not.toThrow();
    expect(() => component!.render(80)).not.toThrow();
    expect(component!.render(80).join('\n')).toContain('fallback body');
  });

  test('Read 图片路径的原生 renderCall 抛错时不冒泡', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.read, { enabled: true, layout: 'legacy' as const });
    const patch = createReadFactory(() => config, deps)({
      renderCall: () => { throw new Error('native call failed'); },
    });
    const call = patch.renderCall!({ path: 'a.png' }, theme, { state: {}, outputPad: 1, isPartial: false, isError: false }) as { render: (w: number) => readonly string[] };
    expect(() => call.render(80)).not.toThrow();
    expect(call.render(80).join('\n')).toContain('read a.png');
  });

  test('Write 原生 renderResult 抛错时不冒泡', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.write, { enabled: true, layout: 'legacy' as const });
    const patch = createWriteFactory(() => config, deps)({
      renderResult: () => { throw new Error('native result failed'); },
    });
    let contentRead = false;
    const result = {
      get content() {
        if (!contentRead) {
          contentRead = true;
          throw new Error('content failure');
        }
        return [{ type: 'text', text: 'fallback body' }];
      },
      details: {},
    };
    const context = { state: {}, args: { path: 'a.ts', content: 'x' }, toolCallId: 'x', argsComplete: true, isError: false };
    let component: { render: (w: number) => readonly string[] } | undefined;
    expect(() => {
      component = patch.renderResult!(result, options, theme, context) as { render: (w: number) => readonly string[] };
    }).not.toThrow();
    expect(() => component!.render(80)).not.toThrow();
    expect(component!.render(80).join('\n')).toContain('fallback body');
  });
});
