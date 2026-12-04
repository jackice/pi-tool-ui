import { describe, expect, test } from 'vitest';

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
class Container {
  render() {
    return [];
  }
}

const deps = { highlightCode: () => [], getLanguageFromPath: () => undefined, Text: Text as never, Container: Container as never };

function setup(tool: 'write' | 'bash', overrides: Record<string, unknown> = {}) {
  const config = structuredClone(DEFAULT_CONFIG);
  config.enabled = true;
  Object.assign(config.tools[tool], { enabled: true, layout: 'omp', cardFirst: true }, overrides);
  const factory = tool === 'write'
    ? createWriteFactory(() => config, deps as never)
    : createBashFactory(() => config, { highlightCode: () => [], Text: Text as never });
  return factory({ renderResult: () => undefined } as never);
}

function callRows(tool: 'write' | 'bash', args: unknown, context: Record<string, unknown>, overrides: Record<string, unknown> = {}) {
  const patch = setup(tool, overrides);
  const component = patch.renderCall!(args, theme, { state: {}, argsComplete: false, isPartial: true, ...context } as never) as { render: (width: number) => string[] };
  return component.render(60);
}

describe('Write Card First', () => {
  test('缺失 content 时首个 Call 仍是 Write 卡片', () => {
    const rows = callRows('write', { path: 'src/cf.ts' }, {});
    const text = rows.join('\n');
    expect(text).toContain('╭─ Write');
    expect(text).toContain('src/cf.ts');
    expect(text).not.toContain('write src/cf.ts');
    expect(rows.length).toBeGreaterThanOrEqual(2);
  });

  test('path 也缺失时使用同形紧凑占位，不编造路径或正文', () => {
    const text = callRows('write', {}, {}).join('\n');
    expect(text).toContain('╭─ Write');
    expect(text).not.toContain('src/');
    expect(text).not.toContain('line');
  });

  test('argsComplete 与 executionStarted 映射为 pending/running', () => {
    const pending = callRows('write', { path: 'a.ts' }, { argsComplete: true }).join('\n');
    expect(pending).toContain('○');
    const running = callRows('write', { path: 'a.ts' }, { argsComplete: true, executionStarted: true }).join('\n');
    expect(running).toContain('●');
  });

  test('cardFirst=false 恢复原有 Text 首帧', () => {
    const rows = callRows('write', { path: 'a.ts' }, {}, { cardFirst: false });
    expect(rows).toEqual(['write a.ts']);
  });

  test('legacy 布局忽略 cardFirst', () => {
    const rows = callRows('write', { path: 'a.ts' }, { argsComplete: true }, { layout: 'legacy' });
    expect(rows).toEqual([]);
  });
});

describe('Card First 与 viewport 四组合', () => {
  test('Write/Bash 的 cardFirst 与 stableStreamingViewport 互不影响', () => {
    for (const tool of ['write', 'bash'] as const) {
      for (const cardFirst of [true, false]) {
        for (const stableStreamingViewport of [true, false]) {
          const args = tool === 'write' ? { path: 'a.ts' } : { command: 'run' };
          const rows = callRows(tool, args, {}, { cardFirst, stableStreamingViewport });
          if (cardFirst) {
            expect(rows.join('\n')).toContain('╭');
          } else {
            expect(rows.join('\n')).not.toContain('╭');
          }
        }
      }
    }
  });
});

describe('Bash Card First', () => {
  test('完整命令第一帧就在 Bash 卡片内', () => {
    const rows = callRows('bash', { command: 'printf ok' }, {});
    const text = rows.join('\n');
    expect(text).toContain('╭');
    expect(text).toContain('$ printf ok');
    expect(text).not.toBe('$ printf ok');
  });

  test('缺失 command 时使用同形紧凑占位', () => {
    const rows = callRows('bash', {}, {});
    expect(rows.join('\n')).toContain('╭');
    expect(rows.join('\n')).not.toContain('$');
  });

  test('argsComplete/executionStarted 映射为 pending/running', () => {
    const pending = callRows('bash', { command: 'run' }, { argsComplete: true }).join('\n');
    expect(pending).toContain('○');
    const running = callRows('bash', { command: 'run' }, { argsComplete: true, executionStarted: true }).join('\n');
    expect(running).toContain('●');
  });

  test('cardFirst=false 恢复裸命令首帧', () => {
    const rows = callRows('bash', { command: 'printf ok' }, {}, { cardFirst: false });
    expect(rows).toEqual(['$ printf ok']);
  });

  test('cardFirst=false 且命令缺失时保持旧 bash 占位', () => {
    expect(callRows('bash', {}, {}, { cardFirst: false })).toEqual(['bash']);
  });
});
