import { describe, expect, test } from 'vitest';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createDiffFactory } from '../../src/renderers/diff.js';

const theme = { fg: (_token: string, text: string) => text, bold: (text: string) => text };
const options = { isPartial: false, expanded: false };
const context = { state: {}, args: { path: 'notes.txt' }, toolCallId: 'call-1' };
const sentinel = { kind: 'peer-result' };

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
    );
    expect(result).toBe(sentinel);
  });

  test('Hashline 适配器抛错时调用原 renderResult', () => {
    const factory = createDiffFactory('hashline')({ renderResult: () => sentinel });
    const result = factory.renderResult!(
      { content: [{ type: 'text', text: 'native' }], details: throwingDetails() },
      options,
      theme,
      context,
    );
    expect(result).toBe(sentinel);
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
    const sentinel = { kind: 'native-result' };
    const patchResult = factory({ renderCall: () => ({ render: () => [] }), renderResult: () => sentinel });
    const result = patchResult.renderResult!(
      { content: [{ type: 'text', text: 'native' }], details: { patch: 'not a patch' } },
      options,
      plain,
      { state: {}, args: { path: 'notes.txt' }, toolCallId: 'x' },
    );
    expect(result).toBe(sentinel);
  });
});
