import type { AgentToolResult, Theme, ToolRenderResultOptions } from '@earendil-works/pi-coding-agent';
import type * as DiffModule from '@jackice/pi-ui/diff';
import type * as ThemeModule from '@jackice/pi-ui/core/theme';
import type * as EditViewModule from '@jackice/pi-ui/views/edit';

import { adaptNativeEdit } from '../adapters/native-edit.js';
import { DEFAULT_CONFIG, type ToolUiConfig } from '../config.js';
import { loadPiUi } from '../integration/pi-ui-lazy.js';
import type { RendererLike, RendererPatch } from '../integration/resolver.js';
import { createOwnedRowsWrapper, frameWidthFor, resolveShellPlan, wrapOwnedCard, type BoxCtor, type ShellPlan } from '../integration/card-host.js';
import type { TuiMouseEvent, TuiMouseEventResult } from '@earendil-works/pi-tui';

import { clearFallback, createGroupWidget, fallbackGroup, groupResultHidden, setFallbackFactory, snapshotOf, updateGroupSnapshot } from '../integration/fallback-group.js';
import { createSafeFallback, diagnosticText } from '../integration/renderer-fallback.js';
import { createPairCall, createPairResult, createPairState, preparePair, resetPair, type PairRenderable, type PairState } from '../integration/slot-pair.js';

const cacheKey = Symbol('pi-tool-ui-diff');
const pairKey = Symbol('pi-tool-ui-diff-pair');
const groupKey = Symbol('pi-tool-ui-diff-group');

interface CachedDiff {
  details: unknown;
  durationMs: number | undefined;
  outputPad: number | undefined;
  theme: Theme;
  expanded: boolean;
  model: DiffModule.EditViewModel;
  view: EditViewModule.EditView;
  gate: PairRenderable;
}

interface ResultContext {
  state: Record<PropertyKey, unknown>;
  args: unknown;
  toolCallId: string;
  durationMs?: number;
  isError?: boolean;
  outputPad?: number;
  invalidate?: () => void;
}

export type DiffFactory = (original: RendererLike, plan?: ShellPlan) => RendererPatch;

export interface DiffDeps {
  Text: new (text: string, paddingX: number, paddingY: number) => { render(width: number): string[] };
  Box?: BoxCtor;
}

export function createDiffFactory(mode: 'edit' | 'hashline', deps: DiffDeps = { Text: class { constructor(public text: string) {} render() { return [this.text]; } } as never }, getConfig: () => ToolUiConfig = () => DEFAULT_CONFIG): DiffFactory {
  const native = mode === 'edit';
  return (original, supplied) => {
    const plan = supplied ?? resolveShellPlan(mode, getConfig().tools[mode].layout, original.renderShell);
    const compact = deps.Box !== undefined && plan.omp && plan.effective === 'self';
    const owned = (child: PairRenderable, theme: Theme, context: { outputPad?: number; isPartial?: boolean; isError?: boolean }) =>
      compact && deps.Box !== undefined ? wrapOwnedCard(deps.Box, child, theme, context) : child;
    const grouped = compact && plan.original === 'default' && deps.Box !== undefined;
    return {
    ...(native ? {} : { renderShell: 'self' as const }),
    ...(getConfig().tools[mode].layout === 'omp' ? {
      renderCall(args: unknown, _theme: Theme, context: { state: Record<PropertyKey, unknown>; outputPad?: number; isPartial?: boolean; isError?: boolean; expanded?: boolean; invalidate?: () => void }) {
        const record = typeof args === 'object' && args !== null ? args as Record<string, unknown> : {};
        const path = typeof record.path === 'string' ? record.path : mode;
        const text = new deps.Text(`${mode} ${path}`, 0, 0);
        const pair = (context.state[pairKey] ??= createPairState()) as PairState;
        if (grouped && deps.Box !== undefined) {
          const group = fallbackGroup(context.state, groupKey);
          updateGroupSnapshot(group, snapshotOf(_theme, context, context.invalidate));
          const widget = createGroupWidget(deps.Box, group);
          const insetCall = owned(text, _theme, context);
          const originalCall = createSafeFallback(
            () => original.renderCall?.(args, _theme, context),
            () => new deps.Text(`${mode}`, 0, 0),
          );
          pair.groupHidden = (width) => groupResultHidden(group, width, context.expanded === true);
          return {
            render: (width: number) => {
              if (preparePair(pair, width)?.kind === 'ready') return [];
              if (pair.fallbackFactory !== undefined) setFallbackFactory(group, pair.fallbackFactory);
              return widget.render(width, originalCall) ?? insetCall.render(width);
            },
            handleMouse: (event: TuiMouseEvent): TuiMouseEventResult | undefined => widget.handleMouse(event, originalCall),
          };
        }
        return createPairCall(pair, owned(text, _theme, context));
      },
    } : {}),
    renderResult(result: AgentToolResult<unknown>, options: ToolRenderResultOptions, theme: Theme, context: ResultContext) {
      const group = fallbackGroup(context.state, groupKey);
      updateGroupSnapshot(group, snapshotOf(theme, {
        outputPad: context.outputPad, isPartial: options.isPartial, isError: context.isError, expanded: options.expanded,
      }, context.invalidate));
      const fallbackComponent = (expanded: boolean): PairRenderable => createSafeFallback(
        () => original.renderResult?.(result, { ...options, expanded }, theme, { ...context, expanded, lastComponent: undefined }),
        () => new deps.Text(diagnosticText(
          result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n'), mode === 'edit' ? 'Edit' : 'Hashline',
        ), 0, 0),
      );
      try {
      if (!options.isPartial && (!native || !context.isError)) {
        const cached = context.state[cacheKey] as CachedDiff | undefined;
        const { durationMs, toolCallId } = context;
        const sameResult = cached !== undefined && cached.details === result.details && cached.durationMs === durationMs
          && cached.outputPad === context.outputPad;
        if (sameResult && cached.theme === theme && cached.expanded === options.expanded) return cached.gate;
        const timing = { toolCallId, ...(durationMs === undefined ? {} : { durationMs }) };
        const model = sameResult ? cached.model : native
          ? adaptNativeEdit(result.details, context.args, timing)
          : loadPiUi<typeof DiffModule>('@jackice/pi-ui/diff').adaptHashlineDetails(result.details, timing);
        if (model !== undefined) {
          const { EditView } = loadPiUi<typeof EditViewModule>('@jackice/pi-ui/views/edit');
          const { fromPiTheme } = loadPiUi<typeof ThemeModule>('@jackice/pi-ui/core/theme');
          const viewConfig = { layout: getConfig().tools[mode].layout };
          const editView = new EditView(fromPiTheme(theme), { model, expanded: options.expanded, ...viewConfig });
          const pair = (context.state[pairKey] ??= createPairState()) as PairState;
          const wrapRows = compact && deps.Box !== undefined ? createOwnedRowsWrapper(deps.Box, theme, context) : undefined;
          resetPair(pair, editView, wrapRows === undefined ? undefined : { frameWidth: frameWidthFor(context.outputPad), wrapRows });
          const content = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n').slice(0, 10_000);
          const fallback = () => new deps.Text(content.length === 0 ? `${mode} result could not be rendered` : content, 0, 0);
          const gate = createPairResult(pair, editView, fallback, options.expanded);
          if (grouped) {
            clearFallback(group);
            pair.fallbackFactory = fallbackComponent;
            pair.groupHidden = (width) => groupResultHidden(group, width, options.expanded);
            setFallbackFactory(group, fallbackComponent);
          }
          context.state[cacheKey] = { details: result.details, durationMs, outputPad: context.outputPad, theme, expanded: options.expanded, model, view: editView, gate };
          return gate;
        }
      }
      } catch {
        // 下游 renderer 是安全回退；异常不能冒泡到宿主。
      }
      if (grouped) {
        setFallbackFactory(group, fallbackComponent);
        return {
          render(width: number) {
            if (groupResultHidden(group, width, options.expanded)) return [];
            return fallbackComponent(group.expandedOverride ?? options.expanded).render(width);
          },
          invalidate() {
            group.resultComponent?.invalidate?.();
          },
        };
      }
      if (compact) {
        const text = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n');
        const fallback = () => new deps.Text(diagnosticText(text, mode === 'edit' ? 'Edit' : 'Hashline'), 0, 0);
        if (original.renderResult !== undefined) {
          return createSafeFallback(() => original.renderResult?.(result, options, theme, context), fallback);
        }
        return fallback();
      }
      if (original.renderResult !== undefined) return original.renderResult(result, options, theme, context);
      const text = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n');
      return new deps.Text(theme.fg('toolOutput', text), 0, 0);
    },
    } as RendererPatch;
  };
}

export const editFactory = createDiffFactory('edit');
export const hashlineFactory = createDiffFactory('hashline');
