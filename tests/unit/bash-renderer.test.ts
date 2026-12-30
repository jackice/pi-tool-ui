import { describe, expect, test } from 'vitest';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createBashFactory } from '../../src/renderers/bash.js';

const theme = { fg: (_token: string, text: string) => text, bold: (text: string) => text };
const options = { isPartial: false, expanded: false };
const sentinel = { render: () => ['native-result'] };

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
    ) as unknown as { render: (w: number) => readonly string[] };
    expect(value.render(80)).toEqual(['native-result']);
  });

  test('原生 renderResult 抛错时不冒泡', () => {
    const factory = createBashFactory();
    const patch = factory({ renderResult: () => { throw new Error('native boom'); } });
    const throwing = new Proxy({}, { get() { throw new Error('details failure'); } });
    let value: { render: (w: number) => readonly string[] } | undefined;
    expect(() => {
      value = patch.renderResult!(
        { content: [{ type: 'text', text: 'fallback body' }], get details() { return throwing; } },
        options,
        theme,
        context(),
      ) as unknown as { render: (w: number) => readonly string[] };
    }).not.toThrow();
    expect(() => value!.render(80)).not.toThrow();
    expect(value!.render(80).join('\n')).toContain('fallback body');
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

  test('legacy layout 不接管 call', () => {
    const factory = createBashFactory();
    const patch = factory({ renderCall: () => ({ kind: 'native-call' }), renderResult: () => undefined });
    expect(patch.renderCall).toBeUndefined();
  });
});

describe('Bash omp 稳定输出视口', () => {
  const plain = { fg: (_token: string, text: string) => text, bold: (text: string) => text } as never;
  class Text {
    constructor(public text: string) {}
    render(width: number) { return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width))); }
  }

  function setup(overrides: Record<string, unknown> = {}) {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.bash, { enabled: true, layout: 'omp', stableStreamingViewport: true, ...overrides });
    const patch = createBashFactory(() => config, { highlightCode: () => [], Text: Text as never })({ renderCall: () => undefined, renderResult: () => undefined });
    const ctx = { state: {}, args: { command: 'run' }, toolCallId: 'bash-stable', isError: false, isPartial: true };
    const lines = Array.from({ length: 30 }, (_, index) => `row ${index + 1}`);
    return { patch, ctx, lines };
  }

  test('partial 输出高度单调到容量后固定', () => {
    const { patch, ctx, lines } = setup();
    const render = patch.renderResult!;
    const heights: number[] = [];
    for (let count = 1; count <= lines.length; count++) {
      const gate = render(
        { content: [{ type: 'text', text: lines.slice(0, count).join('\n') }], details: undefined },
        { isPartial: true, expanded: false },
        plain,
        ctx as never,
      ) as { render: (width: number) => string[] };
      heights.push(gate.render(60).length);
    }
    for (let index = 1; index < heights.length; index++) {
      expect(heights[index]).toBeGreaterThanOrEqual(heights[index - 1]!);
    }
    expect(heights.slice(11)).toEqual(Array(19).fill(16));
  });

  test('final 切回既有尾部预览，expand 不沿用固定高度', () => {
    const { patch, ctx, lines } = setup();
    const render = patch.renderResult!;
    (render(
      { content: [{ type: 'text', text: lines.join('\n') }], details: undefined },
      { isPartial: true, expanded: false },
      plain,
      ctx as never,
    ) as { render: (width: number) => string[] }).render(60);
    const final = render(
      { content: [{ type: 'text', text: lines.join('\n') }], details: undefined },
      { isPartial: false, expanded: false },
      plain,
      ctx as never,
    ) as { render: (width: number) => string[] };
    const finalText = final.render(60).join('\n');
    expect(finalText).toContain('more rows');
    expect(finalText).toContain('row 30');

    const expanded = render(
      { content: [{ type: 'text', text: lines.join('\n') }], details: undefined },
      { isPartial: true, expanded: true },
      plain,
      ctx as never,
    ) as { render: (width: number) => string[] };
    const expandedText = expanded.render(60).join('\n');
    expect(expandedText).toContain('row 1');
    expect(expandedText).not.toContain('earlier output hidden');
  });

  test('关闭开关时保持旧输出预览', () => {
    const { lines } = setup({ stableStreamingViewport: false });
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.bash, { enabled: true, layout: 'omp', stableStreamingViewport: false });
    const off = createBashFactory(() => config, { highlightCode: () => [], Text: Text as never })({ renderCall: () => undefined, renderResult: () => undefined });
    const gate = off.renderResult!(
      { content: [{ type: 'text', text: lines.join('\n') }], details: undefined },
      { isPartial: true, expanded: false },
      plain,
      { state: {}, args: { command: 'run' }, toolCallId: 'off', isError: false, isPartial: true },
    ) as { render: (width: number) => string[] };
    const text = gate.render(60).join('\n');
    expect(text).toContain('more rows');
    expect(text).not.toContain('earlier output hidden');
  });
});
