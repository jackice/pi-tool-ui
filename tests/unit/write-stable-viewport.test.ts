import { describe, expect, test } from 'vitest';

import { DEFAULT_CONFIG, type WriteConfig } from '../../src/config.js';
import { createWriteFactory } from '../../src/renderers/write.js';
import type { RendererPatch } from '../../src/integration/resolver.js';

const theme = { fg: (_token: string, text: string) => text, bold: (text: string) => text, name: 'x', appearance: 'dark', colors: {} } as never;

class Text {
  constructor(public text: string) {}
  render(width: number) {
    return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width)));
  }
}

class Container {
  render() {
    return [];
  }
}

const deps = { highlightCode: () => [], getLanguageFromPath: () => undefined, Text: Text as never, Container: Container as never };

function setup(overrides: Partial<WriteConfig> = {}) {
  const config = structuredClone(DEFAULT_CONFIG);
  config.enabled = true;
  Object.assign(config.tools.write, { enabled: true, layout: 'omp' }, overrides);
  const patch = createWriteFactory(() => config, deps as never)({ renderResult: () => undefined } as never);
  const state: Record<PropertyKey, unknown> = {};
  const lines = Array.from({ length: 40 }, (_, index) => `line ${index + 1}`);
  const context: TestContext = { state, args: {}, toolCallId: 'x', argsComplete: false, isPartial: true, isError: false };
  return { patch, context, lines };
}

interface TestContext {
  state: Record<PropertyKey, unknown>;
  args: unknown;
  toolCallId: string;
  argsComplete: boolean;
  isPartial: boolean;
  isError: boolean;
  executionStarted?: boolean;
}

function renderCall(patch: RendererPatch, context: TestContext, width = 60) {
  const call = patch.renderCall!(context.args, theme, context) as { render: (width: number) => string[] };
  return call.render(width);
}

function renderResult(patch: RendererPatch, context: TestContext, isPartial: boolean, expanded = false, width = 60) {
  const result = { content: [{ type: 'text' as const, text: 'ok' }], details: {} };
  const gate = patch.renderResult!(result, { isPartial, expanded }, theme, context) as { render: (width: number) => string[] };
  return gate.render(width);
}

describe('Write 稳定视口生命周期', () => {
  test('流式饱和前后卡片高度单调不减并固定为 14', () => {
    const { patch, context, lines } = setup();
    const heights: number[] = [];
    for (let count = 1; count <= lines.length; count++) {
      context.args = { path: 'out.txt', content: lines.slice(0, count).join('\n') };
      const callRows = renderCall(patch, context);
      heights.push(callRows.length);
      const resultRows = renderResult(patch, context, true);
      expect(resultRows.length).toBeGreaterThanOrEqual(callRows.length);
      expect(resultRows.length).toBeLessThanOrEqual(14);
    }
    for (let index = 1; index < heights.length; index++) {
      expect(heights[index]).toBeGreaterThanOrEqual(heights[index - 1]!);
    }
    expect(heights.slice(13)).toEqual(Array(27).fill(14));
  });

  test('参数完整等待执行时保留同一高度并显示 running', () => {
    const { patch, context, lines } = setup();
    context.args = { path: 'out.txt', content: lines.join('\n') };
    renderCall(patch, context);
    renderResult(patch, context, true);
    context.argsComplete = true;
    const pending = renderCall(patch, context);
    expect(pending).toHaveLength(14);
    expect(pending.at(-1)).toContain('○');
    context.executionStarted = true;
    const running = renderCall(patch, context);
    expect(running).toHaveLength(14);
    expect(running.at(-1)).toContain('●');
    expect(running.join('\n')).toContain('line 40');
    expect(running.join('\n')).toContain('earlier content hidden');
  });

  test('最终成功一次切换到紧凑 Head，迟到 partial 不恢复流式', () => {
    const { patch, context, lines } = setup();
    context.args = { path: 'out.txt', content: lines.join('\n') };
    renderCall(patch, context);
    renderResult(patch, context, true);
    context.argsComplete = true;
    const call = patch.renderCall!(context.args, theme, context) as { render: (width: number) => string[] };
    expect(call.render(60)).toHaveLength(14);
    const final = renderResult(patch, context, false);
    expect(final[0]).toContain('40 lines');
    expect(final.length).toBeLessThan(14);
    expect(call.render(60)).toEqual([]);
    const late = renderResult(patch, context, true);
    expect(late).toEqual(final);
  });

  test('新一轮参数更新清掉旧 result prepared，Call 不被上轮缓存隐藏', () => {
    const { patch, context, lines } = setup();
    context.args = { path: 'out.txt', content: lines.slice(0, 20).join('\n') };
    renderCall(patch, context);
    renderResult(patch, context, true);
    context.args = { path: 'out.txt', content: lines.slice(0, 21).join('\n') };
    const rows = renderCall(patch, context);
    expect(rows.length).toBeGreaterThan(0);
    expect(rows.join('\n')).toContain('line 21');
  });

  test('缓存命中重新绑定 resultView，Call 不与结果重复显示', () => {
    const { patch, context, lines } = setup();
    context.args = { path: 'out.txt', content: lines.join('\n') };
    renderCall(patch, context);
    const result = { content: [{ type: 'text' as const, text: 'ok' }], details: {} };
    const options = { isPartial: true, expanded: false };
    const first = patch.renderResult!(result, options, theme, context) as { render: (width: number) => string[] };
    expect(first.render(60)).toHaveLength(14);
    const call = patch.renderCall!(context.args, theme, context) as { render: (width: number) => string[] };
    expect(call.render(60).length).toBeGreaterThan(0);
    const again = patch.renderResult!(result, options, theme, context) as { render: (width: number) => string[] };
    expect(again.render(60)).toHaveLength(14);
    expect(call.render(60)).toEqual([]);
  });

  test('final 后宿主再次回调 Call 与迟到 partial 都不恢复流式', () => {
    const { patch, context, lines } = setup();
    context.args = { path: 'out.txt', content: lines.join('\n') };
    renderCall(patch, context);
    renderResult(patch, context, true);
    context.argsComplete = true;
    const call = patch.renderCall!(context.args, theme, context) as { render: (width: number) => string[] };
    expect(call.render(60)).toHaveLength(14);
    const final = renderResult(patch, context, false);
    expect(final[0]).toContain('40 lines');
    const lateCall = patch.renderCall!(context.args, theme, context) as { render: (width: number) => string[] };
    expect(lateCall.render(60)).toEqual([]);
    const latePartial = renderResult(patch, context, true);
    expect(latePartial).toEqual(final);
    expect(lateCall.render(60)).toEqual([]);
  });

  test('主题变化保持同宽高度', () => {
    const { patch, context, lines } = setup();
    context.args = { path: 'out.txt', content: lines.join('\n') };
    renderCall(patch, context);
    expect(renderResult(patch, context, true)).toHaveLength(14);
    const themed = {
      fg: (_token: string, text: string) => `\u001b[36m${text}\u001b[0m`,
      bold: (text: string) => text,
      name: 'y',
      appearance: 'light',
      colors: { keyword: 'blue' },
    } as never;
    const result = { content: [{ type: 'text' as const, text: 'ok' }], details: {} };
    const gate = patch.renderResult!(result, { isPartial: true, expanded: false }, themed, context) as { render: (width: number) => string[] };
    expect(gate.render(60)).toHaveLength(14);
  });

  test('展开/收起按新 epoch 处理，不沿用旧高度', () => {
    const { patch, context, lines } = setup();
    context.args = { path: 'out.txt', content: lines.join('\n') };
    renderCall(patch, context);
    expect(renderResult(patch, context, true)).toHaveLength(14);
    const expanded = renderResult(patch, context, true, true);
    expect(expanded.length).toBeGreaterThan(14);
    context.args = { path: 'out.txt', content: lines.slice(0, 2).join('\n') };
    renderCall(patch, context);
    const collapsed = renderResult(patch, context, true, false);
    expect(collapsed).toHaveLength(4);
  });

  test('宽度变化按新 epoch 重新增长', () => {
    const { patch, context, lines } = setup();
    context.args = { path: 'out.txt', content: lines.join('\n') };
    renderCall(patch, context);
    expect(renderResult(patch, context, true)).toHaveLength(14);
    context.args = { path: 'out.txt', content: lines.slice(0, 2).join('\n') };
    renderCall(patch, context);
    expect(renderResult(patch, context, true, false, 100)).toHaveLength(4);
  });

  test('两个独立 Write 调用不共享视口状态', () => {
    const first = setup();
    first.context.args = { path: 'a.txt', content: first.lines.join('\n') };
    renderCall(first.patch, first.context);
    expect(renderResult(first.patch, first.context, true)).toHaveLength(14);

    const second = setup();
    second.context.args = { path: 'b.txt', content: second.lines.slice(0, 2).join('\n') };
    renderCall(second.patch, second.context);
    expect(renderResult(second.patch, second.context, true)).toHaveLength(4);
  });

  test('同 epoch 内容缩短时 gutter 位数不缩小', () => {
    const { patch, context } = setup();
    const huge = Array.from({ length: 10_001 }, (_, index) => `line ${index + 1}`).join('\n');
    context.args = { path: 'out.txt', content: huge };
    renderCall(patch, context);
    expect(renderResult(patch, context, true)).toHaveLength(14);
    const small = Array.from({ length: 100 }, (_, index) => `line ${index + 1}`).join('\n');
    context.args = { path: 'out.txt', content: small };
    const rows = renderCall(patch, context);
    expect(rows.join('\n')).toContain('   99 line 99');
  });

  test('关闭稳定视口时保持旧预览高度', () => {
    const { patch, context, lines } = setup({ stableStreamingViewport: false });
    context.args = { path: 'out.txt', content: lines.join('\n') };
    expect(renderCall(patch, context).length).toBe(15);
    context.argsComplete = true;
    const rows = renderCall(patch, context);
    expect(rows).toHaveLength(15);
    expect(rows.join('\n')).toContain('line 40');
    expect(rows.join('\n')).toMatch(/more lines|earlier content hidden/);
  });
});
