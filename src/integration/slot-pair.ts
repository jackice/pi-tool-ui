import type { TuiMouseEvent, TuiMouseEventResult } from '@earendil-works/pi-tui';

export interface PairRenderable {
  render(width: number): readonly string[];
  invalidate?(): void;
  handleMouse?(event: TuiMouseEvent): TuiMouseEventResult | undefined;
}

export type PairDecision =
  | { readonly kind: 'ready'; readonly width: number; readonly rows: readonly string[] }
  | { readonly kind: 'empty'; readonly width: number }
  | { readonly kind: 'error'; readonly width: number; readonly error: unknown };

export interface ResetPairOptions {
  readonly frameWidth?: (width: number) => number;
  readonly wrapRows?: (rows: readonly string[], width: number) => readonly string[];
}

export interface PairState {
  resultView?: PairRenderable;
  draftView?: PairRenderable;
  frameWidth?: (width: number) => number;
  wrapRows?: (rows: readonly string[], width: number) => readonly string[];
  draft?: { readonly frame: number; readonly kind: 'ready' | 'empty' | 'error'; readonly rows?: readonly string[]; readonly error?: unknown };
  decision?: PairDecision;
  /** 兼容旧 renderer 的恢复判断；empty/error 同键不再重试。 */
  prepared?: { width: number; rows: readonly string[] };
  failedWidth?: number;
  /** 原始 default fallback 的整组结果工厂，由 result callback 写入。 */
  fallbackFactory?: (expanded: boolean) => PairRenderable;
  /** call 槽已输出整组时，result 槽返回空。 */
  groupHidden?: (width: number) => boolean;
  resultArgs?: unknown;
  forceCall?: boolean;
}

export interface PairGroupAdapter {
  render(width: number, call: PairRenderable, factory: (expanded: boolean) => PairRenderable): readonly string[] | undefined;
  handleMouse?(event: TuiMouseEvent, call: PairRenderable): TuiMouseEventResult | undefined;
}

export function createGroupedPairCall(
  pair: PairState,
  rawCall: PairRenderable,
  normalCall: PairRenderable,
  group?: PairGroupAdapter,
): PairRenderable {
  return {
    render(width: number) {
      pair.forceCall = false;
      const decision = preparePair(pair, width);
      const factory = pair.fallbackFactory;
      if (group !== undefined && factory !== undefined && decision !== undefined && decision.kind !== 'ready') {
        const rows = group.render(width, rawCall, factory);
        if (rows !== undefined) return rows;
      }
      return normalCall.render(width);
    },
    invalidate: () => normalCall.invalidate?.(),
    handleMouse: (event: TuiMouseEvent): TuiMouseEventResult | undefined => {
      if (group !== undefined && pair.fallbackFactory !== undefined) {
        const handled = group.handleMouse?.(event, rawCall);
        if (handled !== undefined) return handled;
      }
      return normalCall.handleMouse?.(event);
    },
  };
}

export function createPairState(): PairState {
  return {};
}

export function resetPair(pair: PairState, view: PairRenderable, options?: ResetPairOptions): void {
  const keepDraft = pair.draftView === view && view !== undefined;
  pair.resultView = view;
  pair.draftView = view;
  pair.frameWidth = options?.frameWidth;
  pair.wrapRows = options?.wrapRows;
  if (!keepDraft) pair.draft = undefined;
  pair.decision = undefined;
  pair.prepared = undefined;
  pair.failedWidth = undefined;
}

/** 纯派生：同宽复用一次决策；空结果与异常分别记录，均不在同宽重试。 */
export function clearPair(pair: PairState): void {
  pair.resultView = undefined;
  pair.draftView = undefined;
  pair.draft = undefined;
  pair.decision = undefined;
  pair.prepared = undefined;
  pair.failedWidth = undefined;
}

export function preparePair(pair: PairState, width: number): PairDecision | undefined {
  const view = pair.draftView ?? pair.resultView;
  if (view === undefined) return undefined;
  if (pair.decision !== undefined && pair.decision.width === width) return pair.decision;
  const frame = pair.frameWidth?.(width) ?? width;
  if (pair.draft === undefined || pair.draft.frame !== frame) {
    try {
      const rows = view.render(frame);
      pair.draft = rows.length === 0 ? { frame, kind: 'empty' } : { frame, kind: 'ready', rows };
    } catch (error) {
      pair.draft = { frame, kind: 'error', error };
    }
  }
  const draft = pair.draft;
  if (draft.kind === 'ready') {
    const rows = pair.wrapRows === undefined ? draft.rows! : pair.wrapRows(draft.rows!, width);
    pair.decision = { kind: 'ready', width, rows };
    pair.prepared = { width, rows };
    pair.failedWidth = undefined;
  } else if (draft.kind === 'empty') {
    pair.decision = { kind: 'empty', width };
    pair.prepared = undefined;
    pair.failedWidth = width;
  } else {
    pair.decision = { kind: 'error', width, error: draft.error };
    pair.prepared = undefined;
    pair.failedWidth = width;
  }
  return pair.decision;
}

export function createPairCall(pair: PairState, call: PairRenderable): PairRenderable {
  return {
    render(width: number) {
      return pair.forceCall === true ? call.render(width) : preparePair(pair, width)?.kind === 'ready' ? [] : call.render(width);
    },
    invalidate: () => call.invalidate?.(),
  };
}

export function createPairResult(
  pair: PairState,
  view: PairRenderable,
  fallback: PairRenderable | (() => PairRenderable),
  expanded = false,
): PairRenderable {
  return {
    render(width: number) {
      pair.forceCall = false;
      const decision = preparePair(pair, width);
      if (decision?.kind === 'ready') return decision.rows;
      if (pair.groupHidden?.(width) === true) return [];
      const component = pair.fallbackFactory?.(expanded) ?? (typeof fallback === 'function' ? fallback() : fallback);
      return component.render(width);
    },
    invalidate() {
      pair.decision = undefined;
      pair.prepared = undefined;
      pair.failedWidth = undefined;
      pair.draft = undefined;
      view.invalidate?.();
    },
  };
}
