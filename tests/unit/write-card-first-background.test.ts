import { describe, expect, test } from 'vitest';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createWriteFactory } from '../../src/renderers/write.js';

const backgrounds: string[] = [];
const theme = {
  fg: (_token: string, text: string) => text,
  bg: (token: string, text: string) => {
    backgrounds.push(token);
    return text;
  },
  bold: (text: string) => text,
  name: 'x',
  appearance: 'dark',
  colors: { text: 'white' },
} as never;

class Text {
  constructor(public text: string) {}
  render(width: number) {
    return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width)));
  }
}

class BgBox {
  private child?: { render: (width: number) => readonly string[] };
  constructor(public paddingX: number, public paddingY: number, private bg?: (line: string) => string) {}
  addChild(child: { render: (width: number) => readonly string[] }) {
    this.child = child;
  }
  setPaddingX(padding: number) {
    this.paddingX = padding;
  }
  render(width: number) {
    return (this.child?.render(width) ?? []).map((line) => this.bg?.(line) ?? line);
  }
  invalidate() {}
}

const deps = {
  Box: BgBox as never,
  highlightCode: () => [],
  getLanguageFromPath: () => undefined,
  Text: Text as never,
  Container: class { render() { return []; } } as never,
};

function setup() {
  const config = structuredClone(DEFAULT_CONFIG);
  config.enabled = true;
  Object.assign(config.tools.write, { enabled: true, layout: 'omp', cardFirst: true });
  const patch = createWriteFactory(() => config, deps as never)({ renderCall: () => undefined, renderResult: () => undefined } as never);
  const result = { content: [{ type: 'text' as const, text: 'ok' }], details: {} };
  const context = { state: {}, args: { path: 'a.ts', content: 'alpha' }, toolCallId: 'x', argsComplete: false, isPartial: true, isError: false };
  return { patch, result, context };
}

describe('Write CF 背景相位', () => {
  test('partial 缓存命中仍使用 pending 背景', () => {
    const { patch, result, context } = setup();
    const options = { isPartial: true, expanded: false };
    const first = patch.renderResult!(result, options, theme, context as never) as { render: (width: number) => string[] };
    const firstRows = first.render(60);
    expect(backgrounds).toContain('toolPendingBg');
    expect(backgrounds).not.toContain('toolSuccessBg');
    const cached = patch.renderResult!(result, options, theme, context as never) as { render: (width: number) => string[] };
    expect(cached.render(60)).toEqual(firstRows);
  });

  test('final 后迟到 partial 保持 final 的 success 背景', () => {
    const { patch, result, context } = setup();
    const partial = patch.renderResult!(result, { isPartial: true, expanded: false }, theme, context as never) as { render: (width: number) => string[] };
    partial.render(60);
    const final = patch.renderResult!(result, { isPartial: false, expanded: false }, theme, context as never) as { render: (width: number) => string[] };
    const finalRows = final.render(60);
    expect(backgrounds).toContain('toolSuccessBg');
    backgrounds.length = 0;
    const late = patch.renderResult!(result, { isPartial: true, expanded: false }, theme, context as never) as { render: (width: number) => string[] };
    expect(late.render(60)).toEqual(finalRows);
    expect(backgrounds).not.toContain('toolPendingBg');
  });
});
