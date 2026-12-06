import { expect, it, vi } from 'vitest';
import { BashAnimation } from '../../src/integration/bash-animation.js';

it('uses one clock for 20 visible executions and stops publishing immediately on end', () => {
  vi.useFakeTimers();
  try {
    const animation = new BashAnimation();
    const draws = Array.from({ length: 20 }, () => vi.fn(() => true));
    for (const [index, draw] of draws.entries()) {
      const id = String(index);
      animation.attach(id, draw);
      animation.start(id);
      animation.attach(id, draw);
    }
    const history = vi.fn(() => true);
    animation.attach('history', history);
    expect(vi.getTimerCount()).toBe(1);
    vi.advanceTimersByTime(119);
    expect(draws[0]).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(draws.every((draw) => draw.mock.calls.length === 1)).toBe(true);
    animation.end('0');
    vi.advanceTimersByTime(120);
    expect(draws[0]).toHaveBeenCalledTimes(1);
    expect(draws[19]).toHaveBeenCalledTimes(2);
    expect(history).not.toHaveBeenCalled();
    animation.clear();
    expect(vi.getTimerCount()).toBe(0);
  } finally {
    vi.useRealTimers();
  }
});

it('isolates a failing card, replaces stale registrations, and wraps after ten frames', () => {
  vi.useFakeTimers();
  try {
    const animation = new BashAnimation();
    const stale = vi.fn(() => true);
    const current = vi.fn((_glyph: string, _ascii: string) => true);
    const broken = vi.fn(() => { throw new Error('测试故障'); });
    animation.start('current');
    animation.start('broken');
    animation.attach('current', stale);
    animation.attach('current', current);
    animation.attach('broken', broken);
    vi.advanceTimersByTime(1320);
    expect(stale).not.toHaveBeenCalled();
    expect(broken).toHaveBeenCalledTimes(1);
    expect(current).toHaveBeenCalledTimes(11);
    expect(current.mock.calls[0]).toEqual(['⠙', '/']);
    expect(current.mock.calls[10]?.[0]).toBe('⠙');
    expect(current.mock.calls[3]?.[1]).toBe('|');
    animation.clear();
    vi.advanceTimersByTime(1000);
    expect(current).toHaveBeenCalledTimes(11);
    expect(vi.getTimerCount()).toBe(0);
  } finally {
    vi.useRealTimers();
  }
});
