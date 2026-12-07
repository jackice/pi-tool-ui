import { describe, expect, it, vi } from 'vitest';
import type { Theme } from '@earendil-works/pi-coding-agent';
import { createImageHost } from '../../src/integration/image-host.js';
import type { ToolUiConfig } from '../../src/config.js';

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
  return {
    prepare: vi.fn(async () => {}),
    view: vi.fn(() => ({ render: () => ['IMG'], invalidate: vi.fn(), delete: () => [], submitted: true })),
    release: vi.fn(),
    reset: vi.fn(),
    dispose: vi.fn(),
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
    const host = createImageHost(() => config, { Text, loadBudget: () => (calls++ === 0 ? first : second) });
    host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' });
    host.reset();
    host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' });
    expect(first.reset).toHaveBeenCalledTimes(1);
    expect(second.prepare).toHaveBeenCalledTimes(1);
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

  it('falls back when the image package or budget is unavailable', () => {
    const host = createImageHost(() => config, { Text, loadBudget: () => { throw new Error('missing'); } });
    expect(host({ content: [{ type: 'image', mimeType: 'image/png', data: 'AAAA' }] }, { showImages: true, expanded: true }, {} as Theme, { state: {}, toolCallId: 't' })).toBeUndefined();
  });
});
