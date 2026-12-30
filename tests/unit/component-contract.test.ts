import { describe, expect, test, vi } from 'vitest';
import { Box, MouseRegion } from '@earendil-works/pi-tui';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createDiffFactory } from '../../src/renderers/diff.js';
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

describe('Pi Component 宿主契约', () => {
  test('Hashline 分组 renderCall 组件实现 invalidate 并可由 MouseRegion 调用', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.hashline, { enabled: true, layout: 'omp' as const });
    const invalidate = vi.fn();
    const patch = createDiffFactory('hashline', { Text: Text as never, Box }, () => config)({
      renderCall: () => ({ render: () => ['native-call'], invalidate }),
      renderResult: () => ({ render: () => ['native-result'] }),
    });
    const context = { state: {}, args: { path: 'notes.txt' }, toolCallId: 'x', outputPad: 1, isPartial: false, isError: false };
    const call = patch.renderCall!({ path: 'notes.txt' }, theme, context);
    patch.renderResult!(
      { content: [{ type: 'text', text: 'native' }], details: { patch: 'not a patch' } },
      options,
      theme,
      context,
    );
    const region = new MouseRegion(call as never, () => undefined);
    expect(() => region.render(60)).not.toThrow();
    expect(() => region.invalidate()).not.toThrow();
    expect(invalidate).toHaveBeenCalled();
  });

  test('Write 终态缓存命中时返回的 renderCall 组件实现 invalidate', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    config.enabled = true;
    Object.assign(config.tools.write, { enabled: true, layout: 'omp' as const, cardFirst: true });
    const deps = {
      Box: Box as never,
      highlightCode: () => [],
      getLanguageFromPath: () => undefined,
      Text: Text as never,
      Container: class { render() { return []; } } as never,
    };
    const patch = createWriteFactory(() => config, deps)({
      renderCall: () => ({ render: () => ['native-call'], invalidate: vi.fn() }),
      renderResult: () => ({ render: () => ['native-result'], invalidate: vi.fn() }),
    });
    const state: Record<PropertyKey, unknown> = {};
    const context = { state, args: { path: 'a.ts', content: 'alpha' }, toolCallId: 'x', argsComplete: true, isPartial: false, isError: false, outputPad: 1 };
    patch.renderResult!(
      { content: [{ type: 'text', text: 'ok' }], details: {} },
      options,
      theme,
      context as never,
    );
    const group = Object.getOwnPropertySymbols(state)
      .map((key) => state[key])
      .find((value): value is { claimed?: unknown } => typeof value === 'object' && value !== null && 'snapshot' in value);
    expect(group).toBeDefined();
    group!.claimed = { width: 60, innerWidth: 58, expanded: false };
    let call: unknown;
    expect(() => {
      call = patch.renderCall!(context.args, theme, context as never);
    }).not.toThrow();
    expect(typeof (call as { invalidate?: unknown }).invalidate).toBe('function');
    const region = new MouseRegion(call as never, () => undefined);
    expect(() => region.render(60)).not.toThrow();
    expect(() => region.invalidate()).not.toThrow();
  });
});
