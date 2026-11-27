import { describe, expect, test } from 'vitest';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createBashFactory } from '../../src/renderers/bash.js';

const theme = { fg: (_token: string, text: string) => text, bold: (text: string) => text };
const options = { isPartial: false, expanded: false };
const sentinel = { kind: 'native-result' };

function context(overrides: Record<string, unknown> = {}) {
  return { state: {}, args: { command: 'pnpm test' }, toolCallId: 'call-1', isError: false, cwd: '/tmp', ...overrides };
}

const result = {
  content: [{ type: 'text', text: 'ok' }],
  details: { truncation: { totalLines: 10, outputLines: 10 } },
};

describe('Bash renderer', () => {
  test('相同内容复用同一 BashView', () => {
    const factory = createBashFactory();
    const patch = factory({ renderResult: () => sentinel });
    const ctx = context();
    const first = patch.renderResult!(result, options, theme, ctx);
    const second = patch.renderResult!(result, options, theme, ctx);
    expect(second).toBe(first);
  });

  test('内容或展开态变化生成新视图', () => {
    const factory = createBashFactory();
    const patch = factory({ renderResult: () => sentinel });
    const ctx = context();
    const first = patch.renderResult!(result, options, theme, ctx);
    const changed = patch.renderResult!(
      { content: [{ type: 'text', text: 'other' }], details: result.details },
      options,
      theme,
      ctx,
    );
    const expanded = patch.renderResult!(result, { isPartial: false, expanded: true }, theme, ctx);
    expect(changed).not.toBe(first);
    expect(expanded).not.toBe(first);
  });

  test('应用 Bash 配置并隐藏重复命令', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    Object.assign(config.tools.bash, { showDuration: false, showCwd: true });
    Object.assign(config.tools.bash.output, { previewRows: 3, showTruncation: false, showFullOutputPath: false });
    const factory = createBashFactory(() => config);
    const patch = factory({ renderResult: () => sentinel });
    const view = patch.renderResult!(
      { content: [{ type: 'text', text: 'a\nb\nc\nd\ne' }], details: undefined },
      options,
      theme,
      context(),
    ) as { render: (width: number) => string[] };
    const text = view.render(70).join('\n');
    expect(text).not.toContain('$ pnpm test');
    expect(text).toContain('/tmp');
    expect(text).not.toContain('ms');
    expect(text).toContain('e');
    expect(text).not.toContain('b');
  });

  test('仅 status/耗时变化也使缓存失效', () => {
    const factory = createBashFactory();
    const patch = factory({ renderResult: () => sentinel });
    const ctx = context();
    const first = patch.renderResult!(result, options, theme, ctx);
    const error = patch.renderResult!(result, options, theme, { ...ctx, isError: true });
    const timed = patch.renderResult!(result, options, theme, { ...ctx, durationMs: 99 });
    expect(error).not.toBe(first);
    expect(timed).not.toBe(first);
  });

  test('适配抛错时回退原 renderResult', () => {
    const factory = createBashFactory();
    const patch = factory({ renderResult: () => sentinel });
    const throwing = new Proxy({}, { get() { throw new Error('details failure'); } });
    const value = patch.renderResult!(
      { content: [], get details() { return throwing; } },
      options,
      theme,
      context(),
    );
    expect(value).toBe(sentinel);
  });
});

describe('Bash omp pair gate', () => {
  const plain = { fg: (_token: string, text: string) => text, bold: (text: string) => text } as never;
  class Text {
    constructor(public text: string) {}
    render(width: number) { return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width))); }
  }

  function ompConfig() {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.bash, { enabled: true, layout: 'omp' as const });
    return config;
  }

  function setup() {
    const factory = createBashFactory(() => ompConfig(), { highlightCode: () => [], Text: Text as never });
    const sentinelCall = { kind: 'native-call' };
    const patch = factory({ renderCall: () => sentinelCall, renderResult: () => undefined });
    const ctx = context();
    return { patch, ctx, sentinelCall };
  }

  test('call 在 result 前显示命令，result 准备成功后同帧隐藏', () => {
    const { patch, ctx } = setup();
    const call = patch.renderCall!({ command: 'pnpm test' }, plain, ctx) as { render: (w: number) => string[] };
    expect(call.render(40).join('\n')).toContain('$ pnpm test');
    const gate = patch.renderResult!(result, options, plain, ctx) as { render: (w: number) => string[] };
    expect(call.render(40)).toEqual([]);
    const text = gate.render(40).join('\n');
    expect(text).not.toContain('Bash');
    expect(text).toContain('$ pnpm test');
    expect(text).toContain('ok');
  });

  test('相同结果复用同一 gate', () => {
    const { patch, ctx } = setup();
    const first = patch.renderResult!(result, options, plain, ctx);
    const second = patch.renderResult!(result, options, plain, ctx);
    expect(second).toBe(first);
  });

  test('legacy layout 交还原生 call', () => {
    const factory = createBashFactory();
    const sentinel = { kind: 'native-call' };
    const patch = factory({ renderCall: () => sentinel, renderResult: () => undefined });
    expect(patch.renderCall!({ command: 'x' }, plain, context())).toBe(sentinel);
  });
});
