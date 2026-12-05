import { describe, expect, test } from 'vitest';

import { callOriginal, createSafeFallback, diagnosticText } from '../../src/integration/renderer-fallback.js';
import type { PairRenderable } from '../../src/integration/slot-pair.js';

const plain = (text: string): PairRenderable => ({ render: () => [text] });

describe('callOriginal', () => {
  test('区分缺失、异常、空结果与正常结果', () => {
    expect(callOriginal(undefined).kind).toBe('missing');
    expect(callOriginal(() => undefined).kind).toBe('missing');
    expect(callOriginal(() => { throw new Error('boom'); }).kind).toBe('error');
    expect(callOriginal(() => ({ render: () => [] })).kind).toBe('ready');
    expect(callOriginal(() => ({ render: () => ['x'] })).kind).toBe('ready');
  });

  test('保留原始组件供后续 render 使用', () => {
    const component = { render: () => ['x'] };
    const call = callOriginal(() => component);
    expect(call.kind).toBe('ready');
    expect(call.kind === 'ready' ? call.component : undefined).toBe(component);
  });
});

describe('createSafeFallback', () => {
  test('缺失或抛错时使用安全诊断，且同键只尝试一次', () => {
    let calls = 0;
    const fallback = createSafeFallback(() => {
      calls += 1;
      throw new Error('render down');
    }, () => plain('diagnostic'));
    expect(fallback.render(10)).toEqual(['diagnostic']);
    expect(fallback.render(20)).toEqual(['diagnostic']);
    expect(calls).toBe(1);
  });

  test('正常组件直接输出，空行数组保持空', () => {
    const empty = createSafeFallback(() => ({ render: () => [] }), () => plain('diagnostic'));
    expect(empty.render(10)).toEqual([]);
    const ready = createSafeFallback(() => ({ render: (width: number) => [`w:${width}`] }), () => plain('diagnostic'));
    expect(ready.render(30)).toEqual(['w:30']);
  });

  test('渲染阶段抛错也回退到诊断且不重试', () => {
    let renders = 0;
    const fallback = createSafeFallback(
      () => ({ render: () => { renders += 1; throw new Error('render failure'); } }),
      () => plain('diagnostic'),
    );
    expect(fallback.render(10)).toEqual(['diagnostic']);
    expect(fallback.render(10)).toEqual(['diagnostic']);
    expect(renders).toBe(1);
  });

  test('invalidate 转发给原始组件', () => {
    let invalidations = 0;
    const fallback = createSafeFallback(
      () => ({ render: () => ['x'], invalidate: () => { invalidations += 1; } }),
      () => plain('diagnostic'),
    );
    fallback.render(10);
    fallback.invalidate?.();
    expect(invalidations).toBe(1);
  });
});

describe('diagnosticText', () => {
  test('清洗控制字符并保留可读内容', () => {
    const text = diagnosticText('a\u0000b\u001B[31mc', 'Read');
    expect(text.includes('\u0000')).toBe(false);
    expect(text.includes('\u001B')).toBe(false);
    expect(text).toContain('b');
    expect(text).toContain('c');
  });

  test('空内容使用工具级提示', () => {
    expect(diagnosticText('', 'Write')).toContain('Write');
  });

  test('超长内容截断并标注', () => {
    const text = diagnosticText('x'.repeat(20_000), 'Bash');
    expect(text.length).toBeLessThan(10_100);
    expect(text).toContain('truncated');
  });
});
