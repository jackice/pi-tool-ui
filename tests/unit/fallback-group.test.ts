import { describe, expect, test, vi } from 'vitest';
import { Box } from '@earendil-works/pi-tui';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createDiffFactory } from '../../src/renderers/diff.js';
import { createGroupWidget, fallbackGroup, groupResultHidden, setFallbackFactory, snapshotOf, updateGroupSnapshot } from '../../src/integration/fallback-group.js';
import { createGroupedPairCall, createPairResult, createPairState, resetPair } from '../../src/integration/slot-pair.js';

const theme = { fg: (_token: string, text: string) => text, bg: (_token: string, text: string) => text };
const options = { isPartial: false, expanded: false };

function ompConfig() {
  const config = structuredClone(DEFAULT_CONFIG);
  config.enabled = true;
  Object.assign(config.tools.hashline, { enabled: true, layout: 'omp' as const });
  return config;
}

class Text {
  constructor(public text: string) {}
  render(width: number) { return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width))); }
}

describe('default → self fallback group', () => {
  test('call 槽输出整组，result 槽同帧为空，padding 点击被拦截', () => {
    const factory = createDiffFactory('hashline', { Text: Text as never, Box }, () => ompConfig());
    const patch = factory({
      renderCall: () => ({ render: () => ['native-call'] }),
      renderResult: () => ({ render: () => ['native-result'] }),
    });
    const state: Record<PropertyKey, unknown> = {};
    const context = { state, args: { path: 'notes.txt' }, toolCallId: 'x', outputPad: 1, isPartial: false, isError: false };
    const call = patch.renderCall!({ path: 'notes.txt' }, theme as never, context) as { render: (w: number) => readonly string[]; handleMouse?: (e: unknown) => unknown };
    expect(call.render(60).join('\n')).toContain('hashline notes.txt');

    const result = patch.renderResult!(
      { content: [{ type: 'text', text: 'native' }], details: { patch: 'not a patch' } },
      options,
      theme as never,
      context,
    ) as { render: (w: number) => readonly string[] };

    const rows = call.render(60);
    expect(rows.length).toBeGreaterThanOrEqual(4);
    expect(rows[0]!.length).toBe(60);
    expect(rows.at(-1)!.length).toBe(60);
    expect(rows[0]!.trim()).toBe('');
    expect(rows.at(-1)!.trim()).toBe('');
    const body = rows.join('\n');
    expect(body).toContain('native-call');
    expect(body).toContain('native-result');
    expect(result.render(60)).toEqual([]);
    expect(call.handleMouse!({ type: 'click', button: 'left', x: 0, y: 0, width: 60, height: rows.length })).toEqual({ handled: true });
    expect(call.handleMouse!({ type: 'click', button: 'left', x: 10, y: 2, width: 60, height: rows.length })).toEqual({ handled: true });
  });

  test('owned 卡片恢复后清除 group，宽度变化重建 Box', () => {
    const factory = createDiffFactory('hashline', { Text: Text as never, Box }, () => ompConfig());
    const patch = factory({ renderResult: () => ({ render: () => ['native-result'] }) });
    const state: Record<PropertyKey, unknown> = {};
    const context = { state, args: { path: 'notes.txt' }, toolCallId: 'x', outputPad: 1, isPartial: false, isError: false };
    const call = patch.renderCall!({ path: 'notes.txt' }, theme as never, context) as { render: (w: number) => readonly string[] };
    call.render(60);
    patch.renderResult!(
      { content: [{ type: 'text', text: 'native' }], details: { patch: 'not a patch' } },
      options,
      theme as never,
      context,
    );
    expect(call.render(60).length).toBeGreaterThanOrEqual(4);
    const wider = call.render(80);
    expect(wider[0]!.length).toBe(80);
  });
});


describe('pair failure 整组 fallback', () => {
  test('owned view 渲染抛错时 call 槽输出原始 call+result，result 槽为空', () => {
    const pair = createPairState();
    resetPair(pair, { render: () => { throw new Error('owned render failed'); } });
    const sentinel = { render: () => ['native-result'] };
    pair.fallbackFactory = () => sentinel;
    const state: Record<PropertyKey, unknown> = {};
    const group = fallbackGroup(state, Symbol('group'));
    group.snapshot = snapshotOf(theme as never, { outputPad: 1, isPartial: false, isError: false, expanded: false });
    pair.groupHidden = (width) => groupResultHidden(group, width, false);
    const widget = createGroupWidget(Box, group);
    const adapter = {
      render: (width: number, call: { render: (w: number) => readonly string[] }, factory: () => { render: () => readonly string[] }) => {
        setFallbackFactory(group, factory);
        return widget.render(width, call);
      },
      handleMouse: (event: never, call: never) => widget.handleMouse(event, call),
    };
    const raw = { render: () => ['raw-call'] };
    const normal = { render: () => ['normal-call'] };
    const call = createGroupedPairCall(pair, raw, normal, adapter as never);
    const rows = call.render(60);
    expect(rows.length).toBeGreaterThanOrEqual(4);
    expect(rows.join('\n')).toContain('raw-call');
    expect(rows.join('\n')).toContain('native-result');
    const result = createPairResult(pair, { render: () => { throw new Error('owned render failed'); } }, sentinel);
    expect(result.render(60)).toEqual([]);
  });
});


describe('group 内展开切换', () => {
  test('press 建立目标，click 切换 expanded 并重建 result', () => {
    const state: Record<PropertyKey, unknown> = {};
    const group = fallbackGroup(state, Symbol('toggle'));
    let renders = 0;
    updateGroupSnapshot(group, snapshotOf(theme as never, { outputPad: 1, expanded: false }, () => { renders += 1; }));
    setFallbackFactory(group, (expanded) => ({ render: () => [`result:${expanded}`] }));
    const widget = createGroupWidget(Box, group);
    const call = { render: () => ['raw-call'] };
    expect(widget.render(60, call)?.join('\n')).toContain('result:false');
    expect(widget.handleMouse({ type: 'press', button: 'left', x: 59, y: 2, width: 60, height: 6 } as never, call)).toEqual({ handled: true });
    expect(widget.handleMouse({ type: 'press', button: 'left', x: 5, y: 5, width: 60, height: 6 } as never, call)).toEqual({ handled: true });
    expect(widget.handleMouse({ type: 'click', button: 'left', x: 0, y: 3, width: 60, height: 6 } as never, call)).toEqual({ handled: true });
    expect(widget.render(60, call)?.join('\n')).toContain('result:false');
    const click = { type: 'click', button: 'left', x: 5, y: 2, width: 60, height: 6 } as never;
    const press = { type: 'press', button: 'left', x: 5, y: 2, width: 60, height: 6 } as never;
    expect(widget.handleMouse(press, call)).toEqual({ handled: true });
    expect(widget.handleMouse(click, call)).toEqual({ handled: true });
    expect(renders).toBe(1);
    expect(widget.render(60, call)?.join('\n')).toContain('result:true');
    expect(widget.handleMouse(press, call)).toEqual({ handled: true });
    expect(widget.render(60, call)?.join('\n')).toContain('result:false');
  });

  test('过期的 press 不会吞掉后续 click', () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date(0));
      const state: Record<PropertyKey, unknown> = {};
      const group = fallbackGroup(state, Symbol('expired-press'));
      updateGroupSnapshot(group, snapshotOf(theme as never, { outputPad: 1, expanded: false }));
      setFallbackFactory(group, (expanded) => ({ render: () => [`result:${expanded}`] }));
      const widget = createGroupWidget(Box, group);
      const call = { render: () => ['raw-call'] };
      widget.render(60, call);
      const press = { type: 'press', button: 'left', x: 5, y: 2, width: 60, height: 6 } as never;
      const click = { type: 'click', button: 'left', x: 5, y: 2, width: 60, height: 6 } as never;
      widget.handleMouse(press, call);
      expect(widget.render(60, call)?.join('\n')).toContain('result:true');
      vi.setSystemTime(new Date(5000));
      widget.handleMouse(click, call);
      expect(widget.render(60, call)?.join('\n')).toContain('result:false');
    } finally {
      vi.useRealTimers();
    }
  });
});
