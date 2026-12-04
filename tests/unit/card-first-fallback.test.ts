import { describe, expect, test, vi } from 'vitest';

vi.mock('@jackice/pi-ui/views/write', () => {
  throw new Error('write module load failure');
});
vi.mock('@jackice/pi-ui/views/bash', () => {
  throw new Error('bash module load failure');
});

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createBashFactory } from '../../src/renderers/bash.js';
import { createWriteFactory } from '../../src/renderers/write.js';

const theme = { fg: (_token: string, text: string) => text, bold: (text: string) => text, name: 'x', appearance: 'dark', colors: {} } as never;

class Text {
  constructor(public text: string) {}
  render(width: number) {
    return this.text.split('\n').map((line) => line.slice(0, Math.max(0, width)));
  }
}

class Box {
  private child?: { render: (width: number) => readonly string[] };
  constructor(public paddingX: number, public paddingY: number) {}
  addChild(child: { render: (width: number) => readonly string[] }) {
    this.child = child;
  }
  setPaddingX(padding: number) {
    this.paddingX = padding;
  }
  render(width: number) {
    return this.child?.render(width) ?? [];
  }
  invalidate() {}
}

function config(tool: 'write' | 'bash') {
  const value = structuredClone(DEFAULT_CONFIG);
  value.enabled = true;
  Object.assign(value.tools[tool], { enabled: true, layout: 'omp', cardFirst: true });
  return value;
}

describe('Card First 模块加载异常回退', () => {
  test('Write 加载失败时保留安全文本，不抛到宿主', () => {
    const deps = { Box: Box as never, highlightCode: () => [], getLanguageFromPath: () => undefined, Text: Text as never, Container: class { render() { return []; } } as never };
    const patch = createWriteFactory(() => config('write'), deps as never)({ renderCall: () => undefined, renderResult: () => undefined } as never);
    const component = patch.renderCall!({ path: 'a.ts' }, theme, { state: {}, argsComplete: false, isPartial: true } as never) as { render: (width: number) => string[] };
    const rows = component.render(40);
    expect(rows.join('\n')).toContain('Write');
  });

  test('Bash 加载失败时回退到原有命令文本', () => {
    const deps = { Box: Box as never, highlightCode: () => [], Text: Text as never };
    const patch = createBashFactory(() => config('bash'), deps as never)({ renderCall: () => undefined, renderResult: () => undefined } as never);
    const component = patch.renderCall!({ command: 'printf ok' }, theme, { state: {}, argsComplete: false, isPartial: true } as never) as { render: (width: number) => string[] };
    expect(component.render(40).join('\n')).toContain('$ printf ok');
  });
});
