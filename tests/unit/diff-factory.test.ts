import { describe, expect, test } from 'vitest';
import { Box } from '@earendil-works/pi-tui';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createDiffFactory } from '../../src/renderers/diff.js';

const theme = { fg: (_token: string, text: string) => text, bold: (text: string) => text };
const options = { isPartial: false, expanded: false };
const context = { state: {}, args: { path: 'notes.txt' }, toolCallId: 'call-1' };
const sentinel = { render: () => ['peer-result'] };

function throwingDetails(): unknown {
  return new Proxy({}, { get() { throw new Error('adapter failure'); } });
}

describe('Diff 渲染失败回退', () => {
  test('Edit 适配器抛错时调用原 renderResult', () => {
    const factory = createDiffFactory('edit')({ renderResult: () => sentinel });
    const result = factory.renderResult!(
      { content: [{ type: 'text', text: 'native' }], details: throwingDetails() },
      options,
      theme,
      context,
    ) as unknown as { render: (w: number) => readonly string[] };
    expect(result.render(80)).toEqual(['peer-result']);
  });

  test('Hashline 适配器抛错时调用原 renderResult', () => {
    const factory = createDiffFactory('hashline')({ renderResult: () => sentinel });
    const result = factory.renderResult!(
      { content: [{ type: 'text', text: 'native' }], details: throwingDetails() },
      options,
      theme,
      context,
    ) as unknown as { render: (w: number) => readonly string[] };
    expect(result.render(80)).toEqual(['peer-result']);
  });

  test('非 compact 路径原生 renderResult 抛错时不冒泡', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.edit, { enabled: true, layout: 'omp' as const });
    const Text = class {
      constructor(public text: string) {}
      render() { return [this.text]; }
    };
    const factory = createDiffFactory('edit', { Text: Text as never }, () => config);
    const patch = factory({ renderResult: () => { throw new Error('native boom'); } });
    const result = patch.renderResult!(
      { content: [{ type: 'text', text: 'fallback body' }], details: { patch: 'not a patch' } },
      options,
      theme,
      context,
    ) as { render: (w: number) => readonly string[] };
    expect(() => result.render(80)).not.toThrow();
    expect(result.render(80).join('\n')).toContain('fallback body');
  });
});

describe('Diff omp pair gate', () => {
  const patch = ['--- notes.txt', '+++ notes.txt', '@@ -1,3 +1,3 @@', ' alpha', '-beta', '+beta2', ' gamma'].join('\n');
  const plain = { fg: (_token: string, text: string) => text, bold: (text: string) => text };
  class Text {
    constructor(public text: string) {}
    render(width: number) { return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width))); }
  }

  function ompConfig() {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.edit, { enabled: true, layout: 'omp' as const });
    return config;
  }

  test('call 在 result 前可见，准备成功后隐藏，正文只出现一次路径', () => {
    const factory = createDiffFactory('edit', { Text: Text as never }, () => ompConfig());
    const sentinel = { kind: 'native-call' };
    const patchResult = factory({ renderCall: () => sentinel, renderResult: () => undefined });
    const ctx = { state: {}, args: { path: 'notes.txt' }, toolCallId: 'x', durationMs: 12 };
    const call = patchResult.renderCall!({ path: 'notes.txt' }, plain, ctx) as { render: (w: number) => string[] };
    expect(call.render(60).join('\n')).toContain('notes.txt');

    const gate = patchResult.renderResult!(
      { content: [{ type: 'text', text: 'native' }], details: { patch } },
      options,
      plain,
      ctx,
    ) as { render: (w: number) => string[] };
    expect(call.render(60)).toEqual([]);
    const text = gate.render(60).join('\n');
    expect(text).toContain('notes.txt');
    expect(text).toContain('+1 -1');
    expect(text.split('notes.txt')).toHaveLength(2);
  });

  test('不可解析 patch 交还原生 renderResult', () => {
    const config = ompConfig();
    const factory = createDiffFactory('edit', { Text: Text as never }, () => config);
    const native = { render: () => ['native-result'] };
    const patchResult = factory({ renderCall: () => ({ render: () => [] }), renderResult: () => native });
    const result = patchResult.renderResult!(
      { content: [{ type: 'text', text: 'native' }], details: { patch: 'not a patch' } },
      options,
      plain,
      { state: {}, args: { path: 'notes.txt' }, toolCallId: 'x' },
    ) as unknown as { render: (w: number) => readonly string[] };
    expect(result.render(80)).toEqual(['native-result']);
  });

  describe('compact 非分组路径的原生回退异常隔离', () => {
    function compactConfig() {
      const config = structuredClone(DEFAULT_CONFIG);
      config.enabled = true;
      Object.assign(config.tools.edit, { enabled: true, layout: 'omp' as const });
      return config;
    }

    function createPatch(nativeResult: () => unknown) {
      const factory = createDiffFactory('edit', { Text: Text as never, Box: Box as never }, () => compactConfig());
      return factory({ renderShell: 'self', renderResult: nativeResult });
    }

    const result = { content: [{ type: 'text', text: 'fallback body' }], details: { patch: 'not a patch' } };
    const context = { state: {}, args: { path: 'notes.txt' }, toolCallId: 'x' };

    test('原生 renderResult 创建抛错时返回可见诊断文本', () => {
      const patch = createPatch(() => { throw new Error('native create failed'); });
      let component: { render(width: number): readonly string[] } | undefined;
      expect(() => {
        component = patch.renderResult!(result, options, plain, context) as { render(width: number): readonly string[] };
      }).not.toThrow();
      expect(component!.render(80).join('\n')).toContain('fallback body');
    });

    test('原生 renderResult 的 render 与 invalidate 抛错时不冒泡', () => {
      const native = {
        render: () => { throw new Error('native render failed'); },
        invalidate: () => { throw new Error('native invalidate failed'); },
      };
      const patch = createPatch(() => native);
      const component = patch.renderResult!(result, options, plain, context) as {
        render(width: number): readonly string[];
        invalidate?: () => void;
      };
      expect(component.render(80).join('\n')).toContain('fallback body');
      expect(() => component.render(80)).not.toThrow();
      expect(() => component.invalidate?.()).not.toThrow();
    });
  });
});
