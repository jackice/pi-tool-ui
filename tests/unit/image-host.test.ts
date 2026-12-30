import { afterAll, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Theme } from '@earendil-works/pi-coding-agent';
import { createImageHost } from '../../src/integration/image-host.js';
import type { PairRenderable } from '../../src/integration/slot-pair.js';
import type { ToolUiConfig } from '../../src/config.js';

beforeEach(() => {
  process.env['TMUX'] = '/tmp/test,1,0';
  process.env['PI_TMUX_IMAGE_FORCE_VISIBLE'] = '1';
});
afterAll(() => {
  delete process.env['TMUX'];
  delete process.env['PI_TMUX_IMAGE_FORCE_VISIBLE'];
});

const config = {
  enabled: true,
  images: { enabled: true, maxWidthCells: 60, maxHeightCells: 20 },
  tools: { read: { enabled: true } },
} as ToolUiConfig;

const Text = class {
  constructor(private readonly text: string) {}
  render() { return [this.text]; }
  invalidate() {}
};

function budget() {
  const viewDelete = vi.fn((): readonly string[] => []);
  const view = { render: () => ['IMG'], invalidate: vi.fn(), delete: viewDelete, submitted: true };
  return {
    prepare: vi.fn(async () => {}),
    view: vi.fn((_key: string, _options: { maxWidthCells: number; maxHeightCells: number }) => view),
    release: vi.fn(),
    reset: vi.fn(),
    dispose: vi.fn(),
    setAttachment: vi.fn(),
    viewDelete,
  };
}

describe('image host', () => {
  it('prepares and renders text/image/text in order', async () => {
    const fake = budget();
    const host = createImageHost(() => config, { Text, loadBudget: () => fake });
    const invalidate = vi.fn();
    const component = host({ content: [
      { type: 'text', text: 'before' },
      { type: 'image', mimeType: 'image/png', data: 'AAAA' },
      { type: 'text', text: 'after' },
    ] }, { showImages: true, expanded: true, isPartial: false, invalidate }, {} as Theme, { state: {}, toolCallId: 't1', invalidate });
    expect(component).toBeDefined();
    expect(component!.render(80)).toEqual(['before', '[preparing image]', 'after']);
    await Promise.resolve();
    await Promise.resolve();
    expect(component!.render(80)).toEqual(['before', 'IMG', 'after']);
    expect(fake.prepare).toHaveBeenCalledTimes(1);
    expect(invalidate).toHaveBeenCalled();
  });

  it('does not prepare when hidden, partial or collapsed', () => {
    const fake = budget();
    const host = createImageHost(() => config, { Text, loadBudget: () => fake });
    const result = { content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] };
    expect(host(result, { showImages: false, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' })).toBeUndefined();
    expect(host(result, { showImages: true, expanded: false }, {} as Theme, { state: {}, toolCallId: 't' })).toBeUndefined();
    expect(host(result, { showImages: true, expanded: true, isPartial: true }, {} as Theme, { state: {}, toolCallId: 't' })).toBeUndefined();
    expect(fake.prepare).not.toHaveBeenCalled();
  });

  it('releases and re-prepares when image data changes', async () => {
    const fake = budget();
    const host = createImageHost(() => config, { Text, loadBudget: () => fake });
    const context = { state: {}, toolCallId: 't2' } as { state: Record<PropertyKey, unknown>; toolCallId: string };
    const first = { content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] };
    host(first, { showImages: true, expanded: true }, {} as Theme, context)!.render(80);
    await Promise.resolve(); await Promise.resolve();
    const second = { content: [{ type: 'image', mimeType: 'image/png', data: 'BBBB' }] };
    host(second, { showImages: true, expanded: true }, {} as Theme, context);
    expect(fake.release).toHaveBeenCalledTimes(1);
    expect(fake.prepare).toHaveBeenCalledTimes(2);
  });

  it('resets the budget and allows a new load after reset', () => {
    const first = budget();
    const second = budget();
    let calls = 0;
    const terminal = { check: () => ({ visible: true }), invalidate: vi.fn() };
    const host = createImageHost(() => config, { Text, loadBudget: () => (calls++ === 0 ? first : second), terminal });
    host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' });
    host.reset();
    host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' });
    expect(first.reset).toHaveBeenCalledTimes(1);
    expect(second.prepare).toHaveBeenCalledTimes(1);
  });

  it('re-renders after an asynchronous terminal probe becomes ready', async () => {
    const fake = budget();
    let ready: (() => void) | undefined;
    let visible = false;
    let peeked = false;
    const terminal = { check: (onReady?: () => void) => { ready = onReady; return { visible, pending: !peeked }; }, peek: () => (peeked ? { visible } : undefined), invalidate: vi.fn() };
    const host = createImageHost(() => config, { Text, loadBudget: () => fake, terminal });
    const context = { state: {}, toolCallId: 't' };
    const result = { content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] };
    const pending = host(result, { showImages: true, expanded: true }, {} as Theme, context)!;
    expect(pending.render(80)).toEqual(['[preparing image]']);
    visible = true;
    peeked = true;
    ready!();
    pending.render(80);
    await Promise.resolve(); await Promise.resolve();
    expect(pending.render(80)).toEqual(['IMG']);
  });

  it('does not grow invalidators when invalidation re-enters the renderer', () => {
    const fake = budget();
    let ready: (() => void) | undefined;
    const terminal = { check: (onReady?: () => void) => { ready = onReady; return { visible: false, pending: true }; }, peek: () => undefined, invalidate: vi.fn() };
    const host = createImageHost(() => config, { Text, loadBudget: () => fake, terminal });
    let calls = 0;
    const context: { state: Record<PropertyKey, unknown>; toolCallId: string; invalidate: () => void } = {
      state: {}, toolCallId: 't',
      invalidate() { calls += 1; if (calls < 8) host(result, { showImages: true, expanded: true }, {} as Theme, context); },
    };
    const result = { content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] };
    host(result, { showImages: true, expanded: true }, {} as Theme, context);
    expect(() => ready!()).not.toThrow();
    expect(calls).toBeGreaterThan(0);
  });

  it('does not probe when images are disabled', () => {
    const disabled = { ...config, images: { ...config.images, enabled: false } } as ToolUiConfig;
    const fake = budget();
    const terminal = { check: vi.fn(() => ({ visible: true })), invalidate: vi.fn() };
    const host = createImageHost(() => disabled, { Text, loadBudget: () => fake, terminal });
    host.prime();
    expect(terminal.check).not.toHaveBeenCalled();
  });

  it('rebuilds the view when measured cell size changes', async () => {
    const fake = budget();
    let size = { widthPx: 17, heightPx: 44 };
    const terminal = { check: () => ({ visible: true, cellSize: size }), invalidate: vi.fn() };
    const host = createImageHost(() => config, { Text, loadBudget: () => fake, terminal });
    const context = { state: {}, toolCallId: 't' };
    const result = { content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] };
    const first = host(result, { showImages: true, expanded: true }, {} as Theme, context)!;
    await Promise.resolve(); await Promise.resolve();
    first.render(80);
    size = { widthPx: 18, heightPx: 45 };
    host(result, { showImages: true, expanded: true }, {} as Theme, context)!.render(80);
    expect(fake.view).toHaveBeenCalledTimes(2);
  });

  it('emits delete bytes when an image result becomes text-only', async () => {
    const fake = budget();
    fake.viewDelete.mockReturnValue(['DEL']);
    const host = createImageHost(() => config, { Text, loadBudget: () => fake });
    const context = { state: {}, toolCallId: 't' };
    host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, context)!.render(80);
    await Promise.resolve(); await Promise.resolve();
    const cleanup = host({ content: [{ type: 'text', text: 'plain' }] }, { showImages: true, expanded: true }, {} as Theme, context);
    expect(cleanup?.render(80)).toEqual(['DEL', 'plain']);
  });

  it('does not probe for text-only results without image history', () => {
    const terminal = { check: vi.fn(() => ({ visible: true })), invalidate: vi.fn() };
    const host = createImageHost(() => config, { Text, loadBudget: () => budget(), terminal });
    expect(host({ content: [{ type: 'text', text: 'plain' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' })).toBeUndefined();
    expect(terminal.check).not.toHaveBeenCalled();
  });

  it('defers to terminal.images settings', () => {
    const fake = budget();
    for (const setting of ['kitty', 'iterm2', false] as const) {
      const host = createImageHost(() => config, { Text, loadBudget: () => fake, terminalImages: () => setting });
      expect(host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' })).toBeUndefined();
    }
    const host = createImageHost(() => config, { Text, loadBudget: () => fake, terminalImages: () => 'auto' });
    expect(host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' })).toBeDefined();
  });

  it('passes measured cell size to the budget view', async () => {
    const fake = budget();
    const terminal = { check: () => ({ visible: true, cellSize: { widthPx: 17, heightPx: 44 } }), invalidate: vi.fn() };
    const host = createImageHost(() => config, { Text, loadBudget: () => fake, terminal });
    const context = { state: {}, toolCallId: 't' };
    host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, context);
    await Promise.resolve(); await Promise.resolve();
    expect(fake.view).toHaveBeenCalledWith('t:0', expect.objectContaining({ cellSize: { widthPx: 17, heightPx: 44 } }));
  });

  it('defers to Pi native image protocols', () => {
    process.env['PI_IMAGE_PROTOCOL'] = 'kitty';
    try {
      const host = createImageHost(() => config, { Text, loadBudget: () => budget() });
      expect(host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' })).toBeUndefined();
    } finally {
      delete process.env['PI_IMAGE_PROTOCOL'];
    }
  });

  it('hides when tmux visibility or passthrough rejects the pane', () => {
    const fake = budget();
    const host = createImageHost(() => config, {
      Text, loadBudget: () => fake,
      terminal: { check: () => ({ visible: false }), peek: () => ({ visible: false }), invalidate: vi.fn() },
    });
    expect(host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' })).toBeUndefined();
    expect(fake.prepare).not.toHaveBeenCalled();
  });

  it('records attachment changes without budget re-entry', async () => {
    const fake = budget();
    let current = 'client-a';
    const terminal = { check: () => ({ visible: true, attachment: current }), invalidate: vi.fn() };
    const host = createImageHost(() => config, { Text, loadBudget: () => fake, terminal });
    const context = { state: {}, toolCallId: 't' };
    host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, context);
    await Promise.resolve(); await Promise.resolve();
    current = 'client-b';
    host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, context);
    await Promise.resolve();
    expect(fake.setAttachment).toHaveBeenLastCalledWith('client-b');
    expect(fake.release).toHaveBeenCalled();
    host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, context);
    expect(fake.prepare).toHaveBeenCalledTimes(2);
  });

  it('manual refresh deletes old views and re-prepares', async () => {
    const fake = budget();
    const terminal = { check: () => ({ visible: true }), invalidate: vi.fn() };
    const host = createImageHost(() => config, { Text, loadBudget: () => fake, terminal });
    const context = { state: {}, toolCallId: 't' };
    host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, context)!.render(80);
    await Promise.resolve(); await Promise.resolve();
    host.refresh();
    expect(fake.viewDelete).toHaveBeenCalledTimes(1);
    expect(fake.dispose).toHaveBeenCalledTimes(1);
    const next = host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, context)!;
    expect(next.render(80)).toContain('[preparing image]');
    expect(fake.prepare).toHaveBeenCalledTimes(2);
  });

  it('exposes a direct attachment switch', () => {
    const fake = budget();
    const host = createImageHost(() => config, { Text, loadBudget: () => fake });
    expect(host.setAttachment('client-b')).toBe(true);
    expect(fake.setAttachment).toHaveBeenCalledWith('client-b');
  });

  it('returns false when an attachment switch exceeds the cleanup budget', () => {
    const fake = budget();
    fake.setAttachment.mockImplementation(() => { throw new Error('full'); });
    const host = createImageHost(() => config, { Text, loadBudget: () => fake });
    expect(host.setAttachment('client-b')).toBe(false);
  });

  it('falls back when the image package or budget is unavailable', () => {
    const host = createImageHost(() => config, { Text, loadBudget: () => { throw new Error('missing'); } });
    expect(host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' })).toBeUndefined();
  });

  it('bounds retained image states and keeps preparing new images', async () => {
    const active = new Map<string, { render: () => string[]; invalidate: () => void; delete: () => string[]; submitted: boolean }>();
    const deleted: string[] = [];
    const limited = {
      prepare: vi.fn(async (key: string) => {
        if (active.has(key)) return;
        if (active.size >= 8) throw new Error('image budget exhausted');
        active.set(key, {
          render: () => ['IMG'],
          invalidate: vi.fn(),
          delete: () => {
            deleted.push(key);
            return [`DEL:${key}`];
          },
          submitted: true,
        });
      }),
      view: vi.fn((key: string) => {
        const view = active.get(key);
        if (view === undefined) throw new Error(`image not prepared: ${key}`);
        return view;
      }),
      release: vi.fn((key: string) => { active.delete(key); }),
      reset: vi.fn(),
      dispose: vi.fn(),
      setAttachment: vi.fn(),
    };
    const host = createImageHost(() => config, { Text, loadBudget: () => limited });
    const result = { content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] };
    const rendered: string[] = [];
    let last: PairRenderable | undefined;
    for (let index = 0; index < 12; index++) {
      last = host(result, { showImages: true, expanded: true, isPartial: false }, {} as Theme, { state: {}, toolCallId: `t${index}` });
      rendered.push(...last!.render(80));
      await Promise.resolve();
      await Promise.resolve();
    }
    expect(last!.render(80)).toEqual(['IMG']);
    expect(active.size).toBeLessThanOrEqual(8);
    expect(deleted).toContain('t0:0');
    expect(rendered).toContain('DEL:t0:0');
  });

  it('keeps cleanup coverage for views that remain registered', async () => {
    const fake = budget();
    fake.viewDelete.mockReturnValue(['DEL']);
    const host = createImageHost(() => config, { Text, loadBudget: () => fake });
    const result = { content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] };
    for (let index = 0; index < 12; index++) {
      host(result, { showImages: true, expanded: true, isPartial: false }, {} as Theme, { state: {}, toolCallId: `t${index}` })!.render(80);
      await Promise.resolve();
      await Promise.resolve();
    }
    expect(host.cleanup().filter((line) => line === 'DEL')).toHaveLength(8);
  });
});
