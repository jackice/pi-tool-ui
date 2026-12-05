import { describe, expect, test } from 'vitest';

import { createPairCall, createPairResult, createPairState, preparePair, resetPair } from '../../src/integration/slot-pair.js';

describe('preparePair', () => {
  test('区分空结果与渲染异常', () => {
    const empty = createPairState();
    resetPair(empty, { render: () => [] });
    expect(preparePair(empty, 10)).toEqual({ kind: 'empty', width: 10 });

    const error = createPairState();
    resetPair(error, { render: () => { throw new Error('boom'); } });
    expect(preparePair(error, 10)).toMatchObject({ kind: 'error', width: 10 });
  });

  test('单空行是有效结果', () => {
    const pair = createPairState();
    resetPair(pair, { render: () => [''] });
    expect(preparePair(pair, 10)).toEqual({ kind: 'ready', width: 10, rows: [''] });
  });

  test('同宽失败只尝试一次，换宽重试', () => {
    let calls = 0;
    const pair = createPairState();
    resetPair(pair, { render: () => { calls += 1; throw new Error('boom'); } });
    expect(preparePair(pair, 10)?.kind).toBe('error');
    expect(preparePair(pair, 10)?.kind).toBe('error');
    expect(calls).toBe(1);
    expect(preparePair(pair, 12)?.kind).toBe('error');
    expect(calls).toBe(2);
  });

  test('resetPair 清除已准备结果', () => {
    const pair = createPairState();
    resetPair(pair, { render: () => ['a'] });
    expect(preparePair(pair, 10)?.kind).toBe('ready');
    resetPair(pair, { render: () => ['b'] });
    expect(preparePair(pair, 10)).toEqual({ kind: 'ready', width: 10, rows: ['b'] });
  });
});

describe('F-keyed draft cache', () => {
  test('W 变化但 F 相同只渲染一次底稿', () => {
    const calls: number[] = [];
    const pair = createPairState();
    const view = { render: (width: number) => { calls.push(width); return [`draft:${width}`]; } };
    resetPair(pair, view, {
      frameWidth: () => 80,
      wrapRows: (rows, width) => rows.map((row) => `${' '.repeat(width - 80)}${row}`),
    });
    expect(preparePair(pair, 80)).toMatchObject({ kind: 'ready', width: 80 });
    // 模拟 outputPad 0→1 后同一底稿更换包装：W 80→82，F 仍为 80。
    resetPair(pair, view, {
      frameWidth: () => 80,
      wrapRows: (rows, width) => rows.map((row) => `${row}${' '.repeat(width - 80)}`),
    });
    expect(preparePair(pair, 82)).toMatchObject({ kind: 'ready', width: 82 });
    expect(calls).toEqual([80]);
    const second = preparePair(pair, 82);
    expect(second?.kind).toBe('ready');
    if (second?.kind === 'ready') expect(second.rows[0]).toBe('draft:80  ');
  });
});

describe('createPairCall', () => {
  const call = { render: (width: number) => [`call:${width}`] };

  test('仅有有效结果时隐藏 call', () => {
    const pair = createPairState();
    resetPair(pair, { render: () => ['result'] });
    const component = createPairCall(pair, call);
    expect(component.render(20)).toEqual([]);
  });

  test('空结果或异常时保留 call', () => {
    for (const view of [{ render: () => [] }, { render: () => { throw new Error('boom'); } }]) {
      const pair = createPairState();
      resetPair(pair, view);
      expect(createPairCall(pair, call).render(20)).toEqual(['call:20']);
    }
  });
});

describe('createPairResult', () => {
  test('有效结果直接输出，空结果与异常使用 fallback', () => {
    const ready = createPairState();
    resetPair(ready, { render: () => ['owned'] });
    expect(createPairResult(ready, { render: () => ['owned'] }, { render: () => ['fallback'] }).render(10)).toEqual(['owned']);

    for (const view of [{ render: () => [] }, { render: () => { throw new Error('boom'); } }]) {
      const pair = createPairState();
      resetPair(pair, view);
      expect(createPairResult(pair, view, { render: () => ['fallback'] }).render(10)).toEqual(['fallback']);
    }
  });

  test('fallback 不会被重复尝试', () => {
    let calls = 0;
    const pair = createPairState();
    resetPair(pair, { render: () => { calls += 1; throw new Error('boom'); } });
    const component = createPairResult(pair, { render: () => [] }, () => ({ render: () => ['fallback'] }));
    expect(component.render(10)).toEqual(['fallback']);
    expect(component.render(10)).toEqual(['fallback']);
    expect(calls).toBe(1);
  });
});
