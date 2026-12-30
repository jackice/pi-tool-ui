import type { AgentToolResult, Theme, ToolRenderResultOptions } from '@earendil-works/pi-coding-agent';
import type * as ReadViewModule from '@jackice/pi-ui/views/read';
import type * as ThemeModule from '@jackice/pi-ui/core/theme';

import { createOwnedRowsWrapper, frameWidthFor, resolveShellPlan, wrapOwnedCard, type BoxCtor, type CardHostContext, type ShellPlan } from '../integration/card-host.js';
import { clearFallback, createGroupWidget, fallbackGroup, groupResultHidden, setFallbackFactory, snapshotOf, updateGroupSnapshot } from '../integration/fallback-group.js';
import { diagnosticText, createSafeFallback } from '../integration/renderer-fallback.js';
import { adaptRead } from '../adapters/read.js';
import { DEFAULT_CONFIG, type ToolUiConfig } from '../config.js';
import { loadPiUi } from '../integration/pi-ui-lazy.js';
import type { RendererLike, RendererPatch } from '../integration/resolver.js';
import { clearPair, createGroupedPairCall, createPairCall, createPairResult, createPairState, resetPair, type PairGroupAdapter, type PairRenderable, type PairState } from '../integration/slot-pair.js';

interface ResultContext {
  state: Record<PropertyKey, unknown>;
  args: unknown;
  toolCallId: string;
  isError?: boolean;
  outputPad?: number;
  invalidate?: () => void;
  showImages?: boolean;
}

const cacheKey = Symbol('pi-tool-ui-read');
const pairKey = Symbol('pi-tool-ui-read-pair');
const groupKey = Symbol('pi-tool-ui-read-group');

interface Cached {
  content: unknown;
  details: unknown;
  expanded: boolean;
  isError: boolean;
  args: unknown;
  config: string;
  outputPad: number | undefined;
  theme: Theme;
  view: import('@jackice/pi-ui/views/read').ReadView;
  gate: PairRenderable;
}

export interface ReadDeps {
  images?: (result: AgentToolResult<unknown>, options: { showImages?: boolean; expanded?: boolean; isPartial?: boolean; invalidate?: () => void }, theme: Theme, context: ResultContext) => PairRenderable | undefined;
  Box?: BoxCtor;
  highlightCode: (code: string, language?: string) => readonly string[];
  getLanguageFromPath: (path: string) => string | undefined;
  Container: new () => { render(width: number): string[] };
  Text: new (text: string, paddingX: number, paddingY: number) => { render(width: number): readonly string[]; invalidate?(): void };
}

export const defaultReadDeps: ReadDeps = {
  highlightCode: () => [],
  getLanguageFromPath: () => undefined,
  Container: class { render() { return []; } } as never,
  Text: class { constructor(public text: string) {} render() { return [this.text]; } } as never,
};

const IMAGE_EXTENSION = /\.(?:png|jpe?g|gif|webp|bmp|tiff?)$/i;

export function createReadFactory(getConfig: () => ToolUiConfig = () => DEFAULT_CONFIG, deps: ReadDeps = defaultReadDeps): (original: RendererLike, plan?: ShellPlan) => RendererPatch {
  return (original, supplied) => {
    const Box = deps.Box;
    const plan = supplied ?? resolveShellPlan('read', getConfig().tools.read.layout, original.renderShell);
    const compact = Box !== undefined && plan.omp && plan.effective === 'self';
    const grouped = compact && plan.original === 'default';
    if (!compact) return createPatch(original, false, undefined, false);
    const patch = createPatch(original, true, Box, grouped);
    const wrap = (fn: (...args: unknown[]) => unknown) => (...args: unknown[]) => {
      const theme = args.at(-2) as Theme;
      const context = args.at(-1) as CardHostContext & { lastComponent?: PairRenderable };
      const child = fn(...args.slice(0, -1), { ...context, lastComponent: undefined }) as PairRenderable | undefined;
      if (!child) return child;
      return wrapOwnedCard(Box as BoxCtor, child, theme, context);
    };
    return {
      renderShell: 'self',
      renderCall: patch.renderCall!,
      renderResult: patch.renderResult!,
    };
  };

  function createPatch(original: RendererLike, compact: boolean, box: BoxCtor | undefined, grouped: boolean): RendererPatch {
    return {
    renderCall(args: unknown, theme: Theme, context: { state: Record<PropertyKey, unknown>; outputPad?: number; isPartial?: boolean; isError?: boolean; invalidate?: () => void }) {
      const record = typeof args === 'object' && args !== null ? args as Record<string, unknown> : {};
      const path = typeof record.path === 'string' ? record.path : '';
      const layout = getConfig().tools.read.layout;
      if (IMAGE_EXTENSION.test(path)) {
        if (!compact) return original.renderCall?.(args, theme, context);
        if (!grouped) {
          return createSafeFallback(
            () => original.renderCall?.(args, theme, context),
            () => new deps.Text(diagnosticText(`read ${path}`, 'Read'), 0, 0),
          );
        }
        return wrapOwnedCard(box!, createSafeFallback(
          () => original.renderCall?.(args, theme, context),
          () => new deps.Text(diagnosticText(`read ${path}`, 'Read'), 0, 0),
        ), theme, context as CardHostContext);
      }
      if (layout !== 'omp') return new deps.Container();
      const pair = (context.state[pairKey] ??= createPairState()) as PairState;
      const text = new deps.Text(path.length === 0 ? 'read' : `read ${path}`, 0, 0);
      const normal = compact && box !== undefined ? createPairCall(pair, wrapOwnedCard(box, text, theme, context as CardHostContext)) : createPairCall(pair, text);
      if (!grouped) return normal;
      const group = fallbackGroup(context.state, groupKey);
      updateGroupSnapshot(group, snapshotOf(theme, context as CardHostContext, context.invalidate));
      pair.groupHidden = (width) => groupResultHidden(group, width, group.snapshot?.expanded ?? false);
      const widget = createGroupWidget(box!, group);
      const adapter: PairGroupAdapter = {
        render: (width, call, factory) => {
          setFallbackFactory(group, factory);
          return widget.render(width, call);
        },
        handleMouse: (event, call) => widget.handleMouse(event, call),
      };
      const originalCall = createSafeFallback(() => original.renderCall?.(args, theme, context), () => text);
      return createGroupedPairCall(pair, originalCall, normal, adapter);
    },
    renderResult(result: AgentToolResult<unknown>, options: ToolRenderResultOptions, theme: Theme, context: ResultContext) {
      const recover = () => createSafeFallback(
        () => original.renderResult?.(result, options, theme, { ...context, lastComponent: undefined }),
        () => new deps.Text(diagnosticText(result.content.flatMap(block => block.type === 'text' ? [block.text] : []).join('\n'), 'Read'), 0, 0),
      );
      const clearResultPair = () => {
        const pair = context.state[pairKey] as PairState | undefined;
        if (pair) {
          clearPair(pair);
        }
        delete context.state[cacheKey];
      };
      const custom = deps.images?.(result, { showImages: context.showImages, expanded: options.expanded, isPartial: options.isPartial, invalidate: context.invalidate }, theme, context);
      if (custom !== undefined) return custom;
      if (result.content.some((block) => block.type === 'image')) {
        if (compact) {
          clearResultPair();
          return recover();
        }
        return original.renderResult?.(result, options, theme, { ...context, lastComponent: undefined });
      }
      try {
        const read = getConfig().tools.read;
        const config = JSON.stringify(read);
        const pair = (context.state[pairKey] ??= createPairState()) as PairState;
        const cached = context.state[cacheKey] as Cached | undefined;
        const same = cached !== undefined
          && cached.content === result.content
          && cached.details === result.details
          && cached.expanded === options.expanded
          && cached.isError === context.isError
          && cached.args === context.args
          && cached.config === config
          && cached.theme === theme;
        if (same) {
          const wrapRows = compact && box !== undefined
            ? createOwnedRowsWrapper(box, theme, { ...context, isPartial: options.isPartial, isError: context.isError } as CardHostContext)
            : undefined;
          resetPair(pair, cached.view, wrapRows === undefined ? undefined : { frameWidth: frameWidthFor(context.outputPad), wrapRows });
          return cached.gate;
        }
        const model = adaptRead({
          args: context.args,
          result: { content: result.content, details: result.details },
          options: { isPartial: options.isPartial, expanded: options.expanded },
          context: { isError: context.isError },
        });
        const { ReadView } = loadPiUi<typeof ReadViewModule>('@jackice/pi-ui/views/read');
        const { fromPiTheme } = loadPiUi<typeof ThemeModule>('@jackice/pi-ui/core/theme');
        if (model.language === undefined && model.path !== undefined) {
          const language = deps.getLanguageFromPath(model.path);
          if (language !== undefined) model.language = language;
        }
        const viewConfig = {
          layout: read.layout,
          previewLines: read.previewLines,
          maxPreviewRows: read.maxPreviewRows,
          lineNumbers: read.lineNumbers,
          showPath: read.layout === 'omp' ? true : model.source !== 'hashline',
          ...(read.highlight ? { highlighter: (code: string, language?: string) => deps.highlightCode(code, language) } : {}),
        };
        const view = new ReadView(fromPiTheme(theme), {
          model,
          expanded: options.expanded,
          config: viewConfig,
        });
        const wrapRows = compact && box !== undefined ? createOwnedRowsWrapper(box, theme, { ...context, isPartial: options.isPartial, isError: context.isError } as CardHostContext) : undefined;
        const pairOptions = wrapRows === undefined ? undefined : { frameWidth: frameWidthFor(context.outputPad), wrapRows };
        resetPair(pair, view, pairOptions);
        const content = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n').slice(0, 10_000);
        const fallback = () => new deps.Text(content.length === 0 ? 'Read result could not be rendered' : content, 0, 0);
        const recoverFor = (expanded: boolean) => compact ? createSafeFallback(
          () => original.renderResult?.(result, { ...options, expanded }, theme, { ...context, expanded, lastComponent: undefined }),
          () => new deps.Text(diagnosticText(result.content.flatMap(block => block.type === 'text' ? [block.text] : []).join('\n'), 'Read'), 0, 0),
        ) : undefined;
        const recovery = compact ? recoverFor(options.expanded) : undefined;
        if (compact) {
          const group = fallbackGroup(context.state, groupKey);
          updateGroupSnapshot(group, snapshotOf(theme, {
            outputPad: context.outputPad, isPartial: options.isPartial, isError: context.isError, expanded: options.expanded,
          }, context.invalidate));
          pair.fallbackFactory = (expanded) => recoverFor(expanded) ?? fallback();
          pair.groupHidden = (width) => groupResultHidden(group, width, options.expanded);
          clearFallback(group);
        }
        const paired = createPairResult(pair, view, recovery ?? fallback, options.expanded);
        const gate = recovery === undefined ? paired : {
          render(width: number) {
            if (pair.groupHidden?.(width) === true) return [];
            return pair.resultView === undefined || pair.failedWidth === width ? recovery.render(width) : paired.render(width);
          },
          invalidate() {
            try {
              paired.invalidate?.();
            } catch {
              pair.resultView = undefined;
            }
            recovery.invalidate?.();
          },
        };
        context.state[cacheKey] = {
          content: result.content, details: result.details, expanded: options.expanded,
          isError: context.isError === true, args: context.args, config, outputPad: context.outputPad, theme, view, gate,
        };
        return gate;
      } catch {
        // 失败回退原生 renderer。
      }
      if (compact) {
        clearResultPair();
        return recover();
      }
      return original.renderResult?.(result, options, theme, context);
    },
    } as RendererPatch;
  }
}
