import type * as PiUiModule from '@jackice/pi-ui';

import { loadPiUi } from './pi-ui-lazy.js';
import type { PairRenderable } from './slot-pair.js';

export type OriginalCall =
  | { readonly kind: 'missing' }
  | { readonly kind: 'error' }
  | { readonly kind: 'ready'; readonly component: PairRenderable };

const DIAGNOSTIC_LIMIT = 10_000;

export function callOriginal(render: (() => PairRenderable | undefined) | undefined): OriginalCall {
  if (render === undefined) return { kind: 'missing' };
  try {
    const component = render();
    if (component === undefined) return { kind: 'missing' };
    return { kind: 'ready', component };
  } catch {
    return { kind: 'error' };
  }
}

function isPairRenderable(value: unknown): value is PairRenderable {
  return typeof value === 'object' && value !== null && 'render' in value && typeof value.render === 'function';
}

/** 安全调用下游原始组件；首次结果（含异常）固定，渲染阶段不再重试。 */
export function createSafeFallback(
  downstream: () => unknown,
  plain: () => PairRenderable,
): PairRenderable {
  let tried = false;
  let component: PairRenderable | undefined;
  let diagnostic: PairRenderable | undefined;
  return {
    render(width) {
      if (!tried) {
        tried = true;
        try {
          const candidate = downstream();
          component = isPairRenderable(candidate) ? candidate : undefined;
        } catch {
          component = undefined;
        }
      }
      if (component !== undefined) {
        try {
          return component.render(width);
        } catch {
          component = undefined;
        }
      }
      diagnostic ??= plain();
      return diagnostic.render(width);
    },
    invalidate() {
      try {
        component?.invalidate?.();
      } catch {
        component = undefined;
      }
    },
    handleMouse(event) {
      try {
        return component?.handleMouse?.(event);
      } catch {
        component = undefined;
        return undefined;
      }
    },
  };
}

export function diagnosticText(content: string, tool = 'Tool'): string {
  const limited = content.slice(0, DIAGNOSTIC_LIMIT);
  let preview: string;
  try {
    preview = loadPiUi<typeof PiUiModule>('@jackice/pi-ui').sanitizeLine(limited);
  } catch {
    // eslint-disable-next-line no-control-regex -- 无 pi-ui 时仍必须移除终端控制序列。
    preview = limited.replace(/[\x00-\x09\x0B-\x1F\x7F-\x9F]/g, '');
  }
  const suffix = limited.length < content.length ? `\n[${tool} display preview truncated]` : '';
  return (preview || `${tool} result could not be rendered`) + suffix;
}
