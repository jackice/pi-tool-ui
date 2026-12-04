import { describe, expect, test } from 'vitest';

import { DEFAULT_CONFIG } from '../../src/config.js';
import { createReadFactory } from '../../src/renderers/read.js';

describe('Read image fallback', () => {
  test('compact layout defers to the native renderer for image results', () => {
    const config = structuredClone(DEFAULT_CONFIG);
    Object.assign(config.tools.read, { enabled: true, layout: 'omp' });

    const rendered = { render: () => ['native image component'] };
    let nativeCalls = 0;
    let receivedResult: unknown;
    let receivedContext: Record<string, unknown> | undefined;

    class Box {
      private child: { render(width: number): readonly string[] } | undefined;
      constructor(_paddingX: number, _paddingY: number, _background?: (line: string) => string) {}
      addChild(child: { render(width: number): readonly string[] }) { this.child = child; }
      setPaddingX(_padding: number) {}
      render(width: number) { return this.child?.render(width) ?? []; }
    }

    const patch = createReadFactory(() => config, {
      Box,
      highlightCode: () => [],
      getLanguageFromPath: () => undefined,
      Container: class { render() { return []; } } as never,
      Text: class {
        constructor(public text: string) {}
        render() { return [this.text]; }
      },
    })({
      renderResult: (result, _options, _theme, context) => {
        nativeCalls++;
        receivedResult = result;
        receivedContext = context as unknown as Record<string, unknown>;
        return rendered;
      },
    });

    const imageResult = { content: [{ type: 'image', data: 'cG5n', mimeType: 'image/png' }], details: {} };
    const theme = { bg: (_token: string, text: string) => text } as never;
    const options = { isPartial: false, expanded: true } as never;
    const context = { state: {}, args: { path: 'fixture.png' }, toolCallId: 'read-image', isError: false, lastComponent: {} };

    const component = patch.renderResult!(imageResult as never, options, theme, context) as { render(width: number): readonly string[] };

    expect(nativeCalls).toBe(0);
    expect(component.render(80)).toEqual(['native image component']);
    expect(nativeCalls).toBe(1);
    expect(receivedResult).toBe(imageResult);
    expect(receivedContext?.lastComponent).toBeUndefined();
  });
});
