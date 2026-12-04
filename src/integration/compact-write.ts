import type { Theme } from '@earendil-works/pi-coding-agent';
import { loadPiUi } from './pi-ui-lazy.js';
import type { PairRenderable } from './slot-pair.js';

export type WriteBox = new (paddingX: number, paddingY: number, background?: (line: string) => string) => PairRenderable & { addChild(child: PairRenderable): void; setPaddingX(padding: number): void };

export interface WriteInsetContext {
  outputPad?: number;
  isPartial?: boolean;
  isError?: boolean;
}

export function insetWrite(Box: WriteBox, child: PairRenderable, theme: Theme, context: WriteInsetContext): PairRenderable {
  const background = context.isPartial ? 'toolPendingBg' : context.isError ? 'toolErrorBg' : 'toolSuccessBg';
  const outputPad = context.outputPad ?? 0;
  let appliedPad = outputPad;
  const box = new Box(outputPad, 0, (line) => theme.bg(background, line));
  box.addChild({
    render: (width) => child.render(width),
    invalidate: () => child.invalidate?.(),
    handleMouse: (event) => child.handleMouse?.(event),
  });
  return {
    render(width: number) {
      if (width <= 0) return [];
      const padding = Math.min(outputPad, Math.floor((width - 1) / 2));
      if (padding !== appliedPad) {
        box.setPaddingX(padding);
        appliedPad = padding;
      }
      return box.render(width);
    },
    invalidate: () => box.invalidate?.(),
    handleMouse: (event) => box.handleMouse?.(event),
  };
}

export function writeFallback(downstream: () => unknown, plain: () => PairRenderable): PairRenderable {
  let component: PairRenderable | undefined;
  let tried = false;
  let fallback: PairRenderable | undefined;
  return {
    render(width) {
      try {
        if (!tried) {
          tried = true;
          component = downstream() as PairRenderable | undefined;
        }
        if (component) return component.render(width);
      } catch {
        component = undefined;
      }
      fallback ??= plain();
      return fallback.render(width);
    },
    handleMouse(event) {
      try {
        return component?.handleMouse?.(event);
      } catch {
        component = undefined;
        return undefined;
      }
    },
    invalidate() {
      try {
        component?.invalidate?.();
      } catch {
        component = undefined;
      }
    },
  };
}

export function writeDiagnostic(content: string, tool = 'Write'): string {
  const limited = content.slice(0, 10_000);
  let preview: string;
  try {
    preview = loadPiUi<typeof import('@jackice/pi-ui')>('@jackice/pi-ui').sanitizeLine(limited);
  } catch {
    // eslint-disable-next-line no-control-regex -- Remove terminal controls without pi-ui.
    preview = limited.replace(/[\x00-\x09\x0B-\x1F\x7F-\x9F]/g, '');
  }
  return (preview || `${tool} result could not be rendered`) + (limited.length < content.length ? `\n[${tool} display preview truncated]` : '');
}
