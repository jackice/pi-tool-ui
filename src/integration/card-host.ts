import type { Theme } from '@earendil-works/pi-coding-agent';
import { RENDER_WIDTH_CAP, resolveHorizontalGeometry } from '@jackice/pi-ui/core/layout';

import type { LayoutMode, ToolName } from '../config.js';
import type { PairRenderable } from './slot-pair.js';

export type Shell = 'default' | 'self';
export type Surface = 'owned-card' | 'original-default' | 'original-self' | 'diagnostic';

export interface ShellPlan {
  readonly original: Shell;
  readonly effective: Shell;
  readonly omp: boolean;
}

export interface Geometry {
  readonly width: number;
  readonly inset: number;
  readonly frameWidth: number;
}

export interface HostSnapshot {
  readonly outputPad: number;
  readonly background: 'toolPendingBg' | 'toolSuccessBg' | 'toolErrorBg';
}

export interface CardHostContext {
  readonly outputPad?: number;
  readonly isPartial?: boolean;
  readonly isError?: boolean;
}

export interface BoxLike extends PairRenderable {
  addChild(child: PairRenderable): void;
  setPaddingX(padding: number): void;
  setBgFn?(background: (line: string) => string): void;
}

export type BoxCtor = new (
  paddingX: number,
  paddingY: number,
  background?: (line: string) => string,
) => BoxLike;

const EMPTY_ROWS: readonly string[] = [];

export function resolveShellPlan(tool: ToolName, layout: LayoutMode, originalShell: Shell | undefined): ShellPlan {
  const original = originalShell ?? 'default';
  if (layout !== 'omp') return { original, effective: original, omp: false };
  if (tool === 'edit') return { original, effective: original, omp: true };
  if (tool === 'hashline') return { original, effective: 'self', omp: true };
  return { original, effective: 'self', omp: true };
}

/** 缺失或非法值按已核实的宿主默认 1；组件测试可用 2/4 等有限非负值。 */
export function normalizeOutputPad(value: number | undefined): number {
  return Number.isFinite(value) && (value as number) >= 0 ? Math.floor(value as number) : 1;
}

export function resolveGeometry(width: number, outputPad: number | undefined): Geometry {
  if (!Number.isFinite(width) || width <= 0 || width > RENDER_WIDTH_CAP) {
    return { width: 0, inset: 0, frameWidth: 0 };
  }
  const geometry = resolveHorizontalGeometry(Math.floor(width), normalizeOutputPad(outputPad));
  return { width: geometry.outerWidth, inset: geometry.left, frameWidth: geometry.innerWidth };
}

export function statusBackground(context: CardHostContext): HostSnapshot['background'] {
  return context.isPartial === true ? 'toolPendingBg' : context.isError === true ? 'toolErrorBg' : 'toolSuccessBg';
}

export interface OwnedRowsWrapper {
  (rows: readonly string[], width: number): readonly string[];
}

/** 把已按 F 渲染好的未包装行按宿主 W 包装；行底稿由 pair 按 F 缓存。 */
export function createOwnedRowsWrapper(Box: BoxCtor, theme: Theme, context: CardHostContext): OwnedRowsWrapper {
  const outputPad = normalizeOutputPad(context.outputPad);
  const background = statusBackground(context);
  let rows: readonly string[] = EMPTY_ROWS;
  let appliedPad = outputPad;
  const box = new Box(outputPad, 0, (line) => theme.bg(background, line));
  box.addChild({ render: () => rows, invalidate: () => undefined });
  return (next, width) => {
    rows = next;
    const geometry = resolveGeometry(width, outputPad);
    if (geometry.width === 0) return EMPTY_ROWS;
    if (geometry.inset !== appliedPad) {
      box.setPaddingX(geometry.inset);
      appliedPad = geometry.inset;
    }
    return box.render(width);
  };
}

export function frameWidthFor(outputPad: number | undefined): (width: number) => number {
  return (width) => resolveGeometry(width, outputPad).frameWidth;
}

export function wrapOwnedCard(
  Box: BoxCtor,
  child: PairRenderable,
  theme: Theme,
  context: CardHostContext,
): PairRenderable {
  const outputPad = normalizeOutputPad(context.outputPad);
  const background = statusBackground(context);
  const box = new Box(outputPad, 0, (line) => theme.bg(background, line));
  box.addChild({
    render: (width) => child.render(width),
    invalidate: () => child.invalidate?.(),
    handleMouse: (event) => child.handleMouse?.(event),
  });
  let appliedPad = outputPad;
  return {
    render(width: number) {
      const geometry = resolveGeometry(width, outputPad);
      if (geometry.width === 0) return EMPTY_ROWS;
      if (geometry.inset !== appliedPad) {
        box.setPaddingX(geometry.inset);
        appliedPad = geometry.inset;
      }
      return box.render(width);
    },
    invalidate: () => box.invalidate?.(),
    handleMouse: (event) => box.handleMouse?.(event),
  };
}
