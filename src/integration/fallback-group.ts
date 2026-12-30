import type { Theme } from '@earendil-works/pi-coding-agent';
import type { TuiMouseEvent, TuiMouseEventResult } from '@earendil-works/pi-tui';

import { resolveGeometry, statusBackground, type BoxCtor, type BoxLike } from './card-host.js';
import type { PairRenderable } from './slot-pair.js';

export interface GroupSnapshot {
  readonly outputPad: number;
  readonly isPartial: boolean;
  readonly isError: boolean;
  readonly expanded: boolean;
  readonly theme: Theme;
  readonly background: ReturnType<typeof statusBackground>;
  readonly requestRender?: () => void;
}

export type GroupResultFactory = (expanded: boolean) => PairRenderable;

export interface FallbackGroupState {
  factory?: GroupResultFactory;
  expandedOverride?: boolean;
  lastPressAt?: number;
  resultComponent?: PairRenderable;
  snapshot?: GroupSnapshot;
  claimed?: { readonly width: number; readonly innerWidth: number; readonly expanded: boolean };
  layout?: { readonly rows: number; readonly width: number; readonly inset: number; readonly paddingY: number };
  cache?: {
    readonly key: string;
    readonly box: BoxLike;
    readonly call: PairRenderable;
    readonly result: PairRenderable;
  };
}

const identities = new WeakMap<object, number>();
let nextIdentity = 1;
const PRESS_CLICK_WINDOW_MS = 1_000;

function identity(value: object): number {
  const existing = identities.get(value);
  if (existing !== undefined) return existing;
  const assigned = nextIdentity++;
  identities.set(value, assigned);
  return assigned;
}

export function fallbackGroup(state: Record<PropertyKey, unknown>, key: symbol): FallbackGroupState {
  return (state[key] ??= {}) as FallbackGroupState;
}

export function snapshotOf(
  theme: Theme,
  context: { outputPad?: number; isPartial?: boolean; isError?: boolean; expanded?: boolean },
  requestRender?: () => void,
): GroupSnapshot {
  return {
    outputPad: context.outputPad ?? 1,
    isPartial: context.isPartial === true,
    isError: context.isError === true,
    expanded: context.expanded === true,
    theme,
    background: statusBackground(context),
    ...(requestRender === undefined ? {} : { requestRender }),
  };
}

/** 只更新快照；本地点击展开优先于宿主 expanded，避免重渲染时被覆盖。 */
export function updateGroupSnapshot(group: FallbackGroupState, snapshot: GroupSnapshot): void {
  group.snapshot = snapshot;
}

function toggleExpanded(group: FallbackGroupState): void {
  const current = group.expandedOverride ?? group.snapshot?.expanded ?? false;
  group.expandedOverride = !current;
  group.resultComponent = undefined;
  group.cache = undefined;
  group.snapshot?.requestRender?.();
}

export function setFallbackFactory(group: FallbackGroupState, factory: GroupResultFactory): void {
  if (group.factory !== factory) {
    group.factory = factory;
    group.resultComponent = undefined;
    group.cache = undefined;
  }
}

export function clearFallback(group: FallbackGroupState): void {
  group.factory = undefined;
  group.resultComponent = undefined;
  group.cache = undefined;
  group.claimed = undefined;
  group.layout = undefined;
}

export function groupResultHidden(group: FallbackGroupState, width: number, expanded: boolean): boolean {
  if (group.claimed === undefined || (group.claimed.width !== width && group.claimed.innerWidth !== width)) return false;
  if (group.expandedOverride !== undefined) return true;
  return group.claimed.expanded === expanded;
}

export interface GroupWidget {
  render(width: number, call: PairRenderable): readonly string[] | undefined;
  handleMouse(event: TuiMouseEvent, call: PairRenderable): TuiMouseEventResult | undefined;
}

export function createGroupWidget(Box: BoxCtor, group: FallbackGroupState): GroupWidget {
  return {
    render(width, call) {
      const snapshot = group.snapshot;
      if (group.factory === undefined || snapshot === undefined) return undefined;
      if (!Number.isFinite(width) || width <= 0) return [];
      const geometry = resolveGeometry(width, snapshot.outputPad);
      if (geometry.width === 0) return [];
      const expanded = group.expandedOverride ?? snapshot.expanded;
      let result = group.resultComponent;
      if (result === undefined) {
        try {
          result = group.factory(expanded);
        } catch {
          return undefined;
        }
        group.resultComponent = result;
      }
      const key = [
        geometry.width, geometry.inset, snapshot.background, identity(snapshot.theme),
        identity(call), identity(result), expanded ? 1 : 0,
      ].join(':');
      let cache = group.cache;
      if (cache === undefined || cache.key !== key) {
        const box = new Box(geometry.inset, 1, (line) => snapshot.theme.bg(snapshot.background, line));
        box.addChild({
          render: (inner) => call.render(inner),
          invalidate: () => call.invalidate?.(),
          handleMouse: (event) => call.handleMouse?.(event),
        });
        box.addChild({
          render: (inner) => result.render(inner),
          invalidate: () => result.invalidate?.(),
          handleMouse: (event) => result.handleMouse?.(event),
        });
        cache = { key, box, call, result };
        group.cache = cache;
      }
      const rows = cache.box.render(geometry.width);
      if (rows.length === 0) return [];
      group.claimed = { width: geometry.width, innerWidth: geometry.frameWidth, expanded };
      group.layout = { rows: rows.length, width: geometry.width, inset: geometry.inset, paddingY: 1 };
      return rows;
    },
    handleMouse(event, call) {
      const layout = group.layout;
      const padding = layout !== undefined && (
        event.y < layout.paddingY || event.y >= layout.rows - layout.paddingY
        || event.x < layout.inset || event.x >= layout.width - layout.inset
      );
      if (event.button === 'left') {
        if (event.type === 'press') {
          if (!padding) {
            toggleExpanded(group);
            group.lastPressAt = Date.now();
          } else {
            group.lastPressAt = undefined;
          }
          return { handled: true };
        }
        if (event.type === 'click') {
          // press 已切换时，随后的合成 click 不再重复切换；过期的 press 不参与配对。
          const pairedPress = !padding
            && group.lastPressAt !== undefined
            && Date.now() - group.lastPressAt <= PRESS_CLICK_WINDOW_MS;
          if (!padding && !pairedPress) toggleExpanded(group);
          group.lastPressAt = undefined;
          return { handled: true };
        }
      }
      const box = group.cache?.box;
      const viaBox = box?.handleMouse?.(event);
      if (viaBox !== undefined) return viaBox;
      return call.handleMouse?.(event);
    },
  };
}
