import { describe, expect, it, vi } from 'vitest';
import type { Theme } from '@earendil-works/pi-coding-agent';
import { createImageBudget } from '@jackice/pi-ui/image';

const converter = vi.hoisted(() => ({
  convert: async (_data: string, _mimeType: string): Promise<{ mimeType: string; data: string } | null> => null,
}));

vi.mock('@earendil-works/pi-coding-agent', () => ({
  convertToPng: (data: string, mimeType: string) => converter.convert(data, mimeType),
}));

import { createImageHost } from '../../src/integration/image-host.js';
import type { ImageBudgetLike } from '../../src/integration/image-host.js';
import type { ToolUiConfig } from '../../src/config.js';

const PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';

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

const terminal = { check: () => ({ visible: true }), invalidate: () => undefined };

function createHost(loadBudget: () => ImageBudgetLike) {
  return createImageHost(() => config, { Text, loadBudget, terminal });
}

async function flush(): Promise<void> {
  for (let index = 0; index < 8; index++) await Promise.resolve();
}

function deferred<T>(): { promise: Promise<T>; resolve: (value: T) => void } {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => { resolve = res; });
  return { promise, resolve };
}

function image(data: string) {
  return { content: [{ type: 'image' as const, mimeType: 'image/png', data }] };
}

describe('图片异步任务生命周期', () => {
  it('移除图片结果后迟到的转换不会重新占用预算', async () => {
    const budget = createImageBudget();
    const conversion = deferred<{ mimeType: string; data: string } | null>();
    converter.convert = () => conversion.promise;
    const host = createHost(() => budget);
    const context = { state: {} as Record<PropertyKey, unknown>, toolCallId: 't' };
    const component = host(
      { content: [{ type: 'image', mimeType: 'image/jpeg', data: 'AAAA' }] },
      { showImages: true, expanded: true, isPartial: false },
      {} as Theme,
      context,
    );
    expect(component).toBeDefined();
    component!.render(80);
    host({ content: [{ type: 'text', text: 'plain' }] }, { showImages: true, expanded: true, isPartial: false }, {} as Theme, context);
    conversion.resolve({ mimeType: 'image/png', data: PNG });
    await flush();
    expect(() => budget.view('t:0', { maxWidthCells: 60, maxHeightCells: 20 })).toThrow();
    converter.convert = async () => ({ mimeType: 'image/png', data: PNG });
  });

  it('数据替换后旧的 prepare 完成不会再次调用 view', async () => {
    const first = deferred<void>();
    const view = { render: () => ['IMG'], invalidate: vi.fn(), delete: () => [], submitted: true };
    const fake = {
      prepare: vi.fn((_key: string, input: { data: string }) => input.data === 'AAAA' ? first.promise : Promise.resolve()),
      view: vi.fn(() => view),
      release: vi.fn(),
      reset: vi.fn(),
      dispose: vi.fn(),
      setAttachment: vi.fn(),
    };
    const host = createHost(() => fake);
    const context = { state: {} as Record<PropertyKey, unknown>, toolCallId: 't' };
    host(image('AAAA'), { showImages: true, expanded: true, isPartial: false }, {} as Theme, context)!.render(80);
    await flush();
    host(image('BBBB'), { showImages: true, expanded: true, isPartial: false }, {} as Theme, context)!.render(80);
    await flush();
    expect(fake.view).toHaveBeenCalledTimes(1);
    first.resolve(undefined);
    await flush();
    expect(fake.view).toHaveBeenCalledTimes(1);
  });

  it('图片数量减少后已移除位置的 prepare 完成不会提交', async () => {
    const second = deferred<void>();
    const view = { render: () => ['IMG'], invalidate: vi.fn(), delete: () => [], submitted: true };
    const fake = {
      prepare: vi.fn((_key: string, input: { data: string }) => input.data === 'BBBB' ? second.promise : Promise.resolve()),
      view: vi.fn(() => view),
      release: vi.fn(),
      reset: vi.fn(),
      dispose: vi.fn(),
      setAttachment: vi.fn(),
    };
    const host = createHost(() => fake);
    const context = { state: {} as Record<PropertyKey, unknown>, toolCallId: 't' };
    host({
      content: [
        { type: 'image', mimeType: 'image/png', data: 'AAAA' },
        { type: 'image', mimeType: 'image/png', data: 'BBBB' },
      ],
    }, { showImages: true, expanded: true, isPartial: false }, {} as Theme, context)!.render(80);
    await flush();
    expect(fake.view).toHaveBeenCalledTimes(1);
    host(image('AAAA'), { showImages: true, expanded: true, isPartial: false }, {} as Theme, context)!.render(80);
    second.resolve(undefined);
    await flush();
    expect(fake.view).toHaveBeenCalledTimes(1);
  });
});

describe('图片删除指令在清理路径中不丢失', () => {
  it('图片结果转为纯文本后未渲染组件直接 cleanup 仍输出删除指令', async () => {
    const host = createHost(() => createImageBudget());
    const context = { state: {} as Record<PropertyKey, unknown>, toolCallId: 't' };
    const component = host(image(PNG), { showImages: true, expanded: true, isPartial: false }, {} as Theme, context)!;
    component.render(80);
    await flush();
    expect(component.render(80).join('')).toContain('a=t');
    const textOnly = host(
      { content: [{ type: 'text', text: 'plain' }] },
      { showImages: true, expanded: true, isPartial: false },
      {} as Theme,
      context,
    );
    expect(textOnly).toBeDefined();
    expect(host.cleanup().join('')).toContain('a=d');
    expect(textOnly!.render(80).join('')).not.toContain('a=d');
    expect(host.cleanup().join('')).not.toContain('a=d');
  });

  it('refresh 后立即 cleanup 仍输出删除指令', async () => {
    const host = createHost(() => createImageBudget());
    const context = { state: {} as Record<PropertyKey, unknown>, toolCallId: 't' };
    const component = host(image(PNG), { showImages: true, expanded: true, isPartial: false }, {} as Theme, context)!;
    component.render(80);
    await flush();
    expect(component.render(80).join('')).toContain('a=t');
    host.refresh();
    expect(host.cleanup().join('')).toContain('a=d');
  });

  it('LRU 淘汰旧状态时输出其尚未消费的删除指令', async () => {
    const host = createHost(() => createImageBudget());
    const oldContext = { state: {} as Record<PropertyKey, unknown>, toolCallId: 'old' };
    const oldComponent = host(image(PNG), { showImages: true, expanded: true, isPartial: false }, {} as Theme, oldContext)!;
    oldComponent.render(80);
    await flush();
    oldComponent.render(80);
    host.refresh();
    const rendered: string[] = [];
    for (let index = 0; index < 8; index++) {
      const component = host(image(PNG), { showImages: true, expanded: true, isPartial: false }, {} as Theme, { state: {}, toolCallId: `n${index}` });
      rendered.push(...component!.render(80));
      await flush();
    }
    expect(rendered.join('')).toContain('a=d');
  });
});
