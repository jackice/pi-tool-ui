import { describe, expect, test } from 'vitest';

import { resolveGeometry, resolveShellPlan, wrapOwnedCard, type BoxLike } from '../../src/integration/card-host.js';
import { Box, type TuiMouseEvent, type TuiMouseEventResult } from '@earendil-works/pi-tui';

import type { PairRenderable } from '../../src/integration/slot-pair.js';

const theme = { bg: (_token: string, text: string) => `<${text}>` } as never;

class FakeBox implements BoxLike {
  static instances: FakeBox[] = [];
  readonly children: PairRenderable[] = [];
  padding: number;
  backgrounds: string[] = [];
  renders = 0;
  invalidations = 0;
  constructor(padding: number, _paddingY: number, background?: (line: string) => string) {
    this.padding = padding;
    this.background = background;
    FakeBox.instances.push(this);
  }
  background?: (line: string) => string;
  addChild(child: PairRenderable): void {
    this.children.push(child);
  }
  setPaddingX(padding: number): void {
    this.padding = padding;
  }
  setBgFn(fn: (line: string) => string): void {
    this.background = fn;
  }
  render(width: number): readonly string[] {
    this.renders += 1;
    const inner = Math.max(1, width - 2 * this.padding);
    const rows = this.children.flatMap((child) => child.render(inner));
    if (rows.length === 0) return [];
    return rows.map((line) => `${' '.repeat(this.padding)}${line}${' '.repeat(this.padding)}`);
  }
  invalidate(): void {
    this.invalidations += 1;
    for (const child of this.children) child.invalidate?.();
  }
  handleMouse(event: TuiMouseEvent): TuiMouseEventResult | undefined {
    for (const child of this.children) {
      const result = child.handleMouse?.(event);
      if (result !== undefined) return result;
    }
    return undefined;
  }
}

describe('resolveShellPlan', () => {
  test('legacy 保持原 Shell 且不启用新布局', () => {
    expect(resolveShellPlan('bash', 'legacy', undefined)).toEqual({ original: 'default', effective: 'default', omp: false });
    expect(resolveShellPlan('hashline', 'legacy', 'default')).toEqual({ original: 'default', effective: 'default', omp: false });
  });

  test('OMP 的 bash/read/write 从 default 转为 self', () => {
    for (const tool of ['bash', 'read', 'write'] as const) {
      expect(resolveShellPlan(tool, 'omp', 'default')).toEqual({ original: 'default', effective: 'self', omp: true });
      expect(resolveShellPlan(tool, 'omp', 'self')).toEqual({ original: 'self', effective: 'self', omp: true });
    }
  });

  test('Native Edit 保留宿主原始 self 并纳入 owned inset', () => {
    expect(resolveShellPlan('edit', 'omp', 'self')).toEqual({ original: 'self', effective: 'self', omp: true });
    expect(resolveShellPlan('edit', 'omp', undefined)).toEqual({ original: 'default', effective: 'default', omp: true });
  });

  test('Hashline 在 OMP 下强制 self', () => {
    expect(resolveShellPlan('hashline', 'omp', 'default')).toEqual({ original: 'default', effective: 'self', omp: true });
    expect(resolveShellPlan('hashline', 'omp', 'self')).toEqual({ original: 'self', effective: 'self', omp: true });
  });
});

describe('resolveGeometry', () => {
  test('使用宿主 outputPad 计算外框与内宽', () => {
    expect(resolveGeometry(80, 1)).toEqual({ width: 80, inset: 1, frameWidth: 78 });
    expect(resolveGeometry(80, 0)).toEqual({ width: 80, inset: 0, frameWidth: 80 });
    expect(resolveGeometry(80, 4)).toEqual({ width: 80, inset: 4, frameWidth: 72 });
  });

  test('非法或缺失 outputPad 按宿主默认 1', () => {
    for (const value of [undefined, Number.NaN, -1, Number.POSITIVE_INFINITY]) {
      expect(resolveGeometry(80, value as number)).toEqual({ width: 80, inset: 1, frameWidth: 78 });
    }
  });

  test('零宽与超限宽度返回空几何', () => {
    expect(resolveGeometry(0, 1)).toEqual({ width: 0, inset: 0, frameWidth: 0 });
    expect(resolveGeometry(-4, 1)).toEqual({ width: 0, inset: 0, frameWidth: 0 });
    expect(resolveGeometry(65_536, 1)).toEqual({ width: 0, inset: 0, frameWidth: 0 });
  });

  test('极窄宽度 clamp inset', () => {
    expect(resolveGeometry(3, 1)).toEqual({ width: 3, inset: 1, frameWidth: 1 });
    expect(resolveGeometry(1, 1)).toEqual({ width: 1, inset: 0, frameWidth: 1 });
  });
});

describe('wrapOwnedCard', () => {
  const child: PairRenderable = { render: (width) => [`child:${width}`] };

  test('self surface 按 outputPad 应用 inset 与状态背景', () => {
    const wrapped = wrapOwnedCard(FakeBox, child, theme, { outputPad: 1, isPartial: false, isError: false });
    const lines = wrapped.render(10);
    expect(lines).toEqual([' child:8 ']);
    expect(wrapped.render(10)).toEqual([' child:8 ']);
  });

  test('宽度变化时按新几何更新 padding', () => {
    FakeBox.instances = [];
    const wrapped = wrapOwnedCard(FakeBox, child, theme, { outputPad: 1, isPartial: false, isError: false });
    wrapped.render(20);
    wrapped.render(20);
    wrapped.render(10);
    expect(FakeBox.instances).toHaveLength(1);
    expect(FakeBox.instances[0]!.padding).toBe(1);
    wrapped.render(1);
    expect(FakeBox.instances[0]!.padding).toBe(0);
  });

  test('零宽与超限宽度返回空且不调用子组件', () => {
    let calls = 0;
    const counted: PairRenderable = { render: (width) => { calls += 1; return [`x:${width}`]; } };
    const wrapped = wrapOwnedCard(FakeBox, counted, theme, { outputPad: 1, isPartial: true });
    expect(wrapped.render(0)).toEqual([]);
    expect(wrapped.render(65_536)).toEqual([]);
    expect(calls).toBe(0);
  });

  test('W=80/P=0 与 W=82/P=1 使用同一内宽且正常复用', () => {
    const seen: number[] = [];
    const counter: PairRenderable = { render: (width) => { seen.push(width); return [`x:${width}`]; } };
    wrapOwnedCard(FakeBox, counter, theme, { outputPad: 0 }).render(80);
    wrapOwnedCard(FakeBox, counter, theme, { outputPad: 1 }).render(82);
    expect(seen).toEqual([80, 80]);
  });

  test('空行数组保持空，单空行保留一行', () => {
    const empty = wrapOwnedCard(FakeBox, { render: () => [] }, theme, { outputPad: 1 });
    const blank = wrapOwnedCard(FakeBox, { render: () => [''] }, theme, { outputPad: 1 });
    expect(empty.render(10)).toEqual([]);
    expect(blank.render(10).length).toBe(1);
  });

  test('鼠标与 invalidate 转发到子组件一次', () => {
    let invalidations = 0;
    let clicks = 0;
    const target: PairRenderable = {
      render: () => ['x'],
      invalidate: () => { invalidations += 1; },
      handleMouse: () => { clicks += 1; return { handled: true } as never; },
    };
    const wrapped = wrapOwnedCard(FakeBox, target, theme, { outputPad: 1 });
    wrapped.handleMouse?.({} as never);
    wrapped.invalidate?.();
    expect(clicks).toBe(1);
    expect(invalidations).toBe(1);
  });
});


describe('wrapOwnedCard with real Pi Box', () => {
  test('真实 Box 外宽与内宽一致且只应用一次 padding', () => {
    const themeWithBg = { bg: (_token: string, text: string) => text } as never;
    const seen: number[] = [];
    const wrapped = wrapOwnedCard(Box, { render: (width) => { seen.push(width); return [`inner:${width}`]; } },
      themeWithBg, { outputPad: 1 });
    const lines = wrapped.render(20);
    expect(seen).toEqual([18]);
    expect(lines).toHaveLength(1);
    expect(lines[0]!.startsWith(' ')).toBe(true);
    expect(lines[0]!.length).toBe(20);
    expect(lines[0]).toContain('inner:18');
    expect(wrapped.render(20)).toHaveLength(1);
    expect(seen).toEqual([18, 18]);
  });
});


describe('real Box width reuse', () => {
  test('W=80/P=0 与 W=82/P=1 共享同一子组件且内宽均为 80', () => {
    const seen: number[] = [];
    const child: PairRenderable = { render: (width) => { seen.push(width); return [`child:${width}`]; } };
    wrapOwnedCard(Box, child, theme, { outputPad: 0 }).render(80);
    wrapOwnedCard(Box, child, theme, { outputPad: 1 }).render(82);
    expect(seen).toEqual([80, 80]);
  });
});
