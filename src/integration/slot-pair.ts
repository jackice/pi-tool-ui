import type { TuiMouseEvent, TuiMouseEventResult } from '@earendil-works/pi-tui';

export interface PairRenderable {
  render(width: number): readonly string[];
  invalidate?(): void;
  handleMouse?(event: TuiMouseEvent): TuiMouseEventResult | undefined;
}

export interface PairState {
  resultView?: PairRenderable;
  prepared?: { width: number; rows: readonly string[] };
  failedWidth?: number;
}

export function createPairState(): PairState {
  return {};
}

export function resetPair(pair: PairState, view: PairRenderable): void {
  pair.resultView = view;
  pair.prepared = undefined;
  pair.failedWidth = undefined;
}

/** 纯派生：同宽复用已准备行；失败后同宽不再重试，避免每帧抛错。 */
export function preparePair(pair: PairState, width: number): readonly string[] | undefined {
  if (pair.prepared !== undefined && pair.prepared.width === width) return pair.prepared.rows;
  if (pair.failedWidth === width || pair.resultView === undefined) return undefined;
  try {
    const rows = pair.resultView.render(width);
    if (rows.length === 0) throw new Error('empty rows');
    pair.prepared = { width, rows };
    return rows;
  } catch {
    pair.failedWidth = width;
    return undefined;
  }
}

export function createPairCall(pair: PairState, call: PairRenderable): PairRenderable {
  return {
    render(width: number) {
      return preparePair(pair, width) === undefined ? call.render(width) : [];
    },
    invalidate: () => call.invalidate?.(),
  };
}

export function createPairResult(pair: PairState, view: PairRenderable, fallback: PairRenderable | (() => PairRenderable)): PairRenderable {
  return {
    render(width: number) {
      const prepared = pair.prepared;
      if (prepared !== undefined && prepared.width === width) return prepared.rows;
      try {
        const rows = view.render(width);
        if (rows.length === 0) throw new Error('empty rows');
        pair.prepared = { width, rows };
        return rows;
      } catch {
        const component = typeof fallback === 'function' ? fallback() : fallback;
        return component.render(width);
      }
    },
    invalidate() {
      pair.prepared = undefined;
      pair.failedWidth = undefined;
      view.invalidate?.();
    },
  };
}
