import type { AgentToolResult, Theme, ToolRenderResultOptions } from '@earendil-works/pi-coding-agent';
import type * as WriteViewModule from '@jackice/pi-ui/views/write';
import type * as ThemeModule from '@jackice/pi-ui/core/theme';

import { createOwnedRowsWrapper, frameWidthFor, resolveGeometry, resolveShellPlan, wrapOwnedCard, type BoxCtor, type CardHostContext, type ShellPlan } from '../integration/card-host.js';
import { clearFallback, createGroupWidget, fallbackGroup, groupResultHidden, setFallbackFactory, snapshotOf, updateGroupSnapshot } from '../integration/fallback-group.js';
import { createSafeFallback, diagnosticText } from '../integration/renderer-fallback.js';
import { adaptWrite } from '../adapters/write.js';
import { DEFAULT_CONFIG, type ToolUiConfig } from '../config.js';
import { loadPiUi } from '../integration/pi-ui-lazy.js';
import type { RendererLike, RendererPatch } from '../integration/resolver.js';
import { clearPair, createGroupedPairCall, createPairCall, createPairResult, createPairState, resetPair, type PairGroupAdapter, type PairRenderable, type PairState } from '../integration/slot-pair.js';

interface ResultContext extends CardHostContext {
  invalidate?: () => void;
  state: Record<PropertyKey, unknown>;
  args: unknown;
  toolCallId: string;
  argsComplete: boolean;
  isError?: boolean;
}

const cacheKey = Symbol('pi-tool-ui-write');
const callKey = Symbol('pi-tool-ui-write-call');
const groupKey = Symbol('pi-tool-ui-write-group');
const pairKey = Symbol('pi-tool-ui-write-pair');
const viewportKey = Symbol('pi-tool-ui-write-viewport');

interface CachedCall {
  path: string;
  content: string | undefined;
  argsComplete: boolean;
  executionStarted: boolean;
  config: string;
  themeKey: string;
  outputPad: number | undefined;
  view: import('@jackice/pi-ui/views/write').WriteView;
}

interface ViewportRuntime {
  width: number;
  height: number;
  digits: number;
  generation: number;
  expanded: boolean;
  finalized: boolean;
}

interface ViewportDraft {
  width: number;
  height: number;
  digits?: number;
}

function readViewportDraft(view: import('@jackice/pi-ui/views/write').WriteView): ViewportDraft | undefined {
  const candidate = view as { viewportDraft?: () => ViewportDraft };
  return typeof candidate.viewportDraft === 'function' ? candidate.viewportDraft() : undefined;
}

function viewportRuntime(state: Record<PropertyKey, unknown>): ViewportRuntime {
  return (state[viewportKey] ??= {
    width: 0,
    height: 0,
    digits: 0,
    generation: 0,
    expanded: false,
    finalized: false,
  }) as ViewportRuntime;
}



interface Cached {
  content: unknown;
  details: unknown;
  expanded: boolean;
  isPartial: boolean;
  isError: boolean;
  argsComplete: boolean;
  args: unknown;
  config: string;
  themeKey: string;
  outputPad: number | undefined;
  theme?: Theme;
  view: PairRenderable;
  pairOptions?: import('../integration/slot-pair.js').ResetPairOptions;
  gate: PairRenderable;
}

export function writeThemeRevision(theme: Theme): string {
  return `${theme.name ?? ''}:${theme.appearance}:${JSON.stringify(theme.colors)}`;
}

export interface WriteDeps {
  Box?: BoxCtor;
  highlightCode: (code: string, language?: string) => readonly string[];
  getLanguageFromPath: (path: string) => string | undefined;
  Text: new (text: string, paddingX: number, paddingY: number) => { render(width: number): string[] };
  Container: new () => { render(width: number): string[] };
}

export const defaultWriteDeps: WriteDeps = {
  highlightCode: () => [],
  getLanguageFromPath: () => undefined,
  Text: class { constructor(public text: string) {} render() { return [this.text]; } } as never,
  Container: class { render() { return []; } } as never,
};

export function highlightWrite(code: string, language?: string, deps: WriteDeps = defaultWriteDeps): readonly string[] {
  return deps.highlightCode(code, language);
}

export function createWriteFactory(getConfig: () => ToolUiConfig = () => DEFAULT_CONFIG, deps: WriteDeps = defaultWriteDeps): (original: RendererLike, plan?: ShellPlan) => RendererPatch {
  return (original, supplied) => {
    const Box = deps.Box;
    const plan = supplied ?? resolveShellPlan('write', getConfig().tools.write.layout, original.renderShell);
    const compact = Box !== undefined && plan.omp && plan.effective === 'self';
    const grouped = compact && plan.original === 'default';
    const inset = (child: PairRenderable, theme: Theme, ctx: CardHostContext) =>
      compact && Box !== undefined ? wrapOwnedCard(Box as BoxCtor, child, theme, ctx) : child;
    const insetRows = (box: BoxCtor | undefined, theme: Theme, ctx: CardHostContext) =>
      compact && box !== undefined ? createOwnedRowsWrapper(box, theme, ctx) : undefined;
    return {
      ...(compact ? { renderShell: 'self' as const } : {}),
      renderCall(args: unknown, theme: Theme, context: { state: Record<PropertyKey, unknown>; argsComplete: boolean; isPartial: boolean; executionStarted?: boolean; invalidate?: () => void } & CardHostContext) {
        const fallback = () => new deps.Text('Write arguments could not be rendered', 0, 0);
        try {
          const runtime = viewportRuntime(context.state);
          const cachedResult = context.state[cacheKey] as Cached | undefined;
          const cachedFinal = cachedResult?.isPartial === false;
          if (cachedFinal) {
            // 终态后若 group 仍持有 fallback，必须重建 call 槽，否则点击重渲染会双槽为空。
            if (!grouped || Box === undefined) return new deps.Container();
            const group = fallbackGroup(context.state, groupKey);
            if (group.claimed === undefined) return new deps.Container();
            const widget = createGroupWidget(Box, group);
            const rawCall = createSafeFallback(
              () => original.renderCall?.(args, theme, { ...context, lastComponent: undefined }), fallback,
            );
            return {
              render: (width: number) => widget.render(width, rawCall) ?? [],
              invalidate: () => {
                rawCall.invalidate?.();
                group.cache?.box.invalidate?.();
              },
              handleMouse: (event: unknown) => widget.handleMouse(event as never, rawCall),
            };
          }
          if (runtime.finalized) {
            runtime.width = 0;
            runtime.height = 0;
            runtime.digits = 0;
          }
          runtime.generation += 1;
          runtime.finalized = false;
          const pair = context.state[pairKey] as PairState | undefined;
          if (grouped && pair !== undefined) {
            clearPair(pair);
          } else if (pair !== undefined) {
            pair.forceCall = cachedResult?.isPartial === true;
          }
          const child = renderWriteCall(args, theme, context);
          const ownedCall = compact ? inset(child, theme, context) : child;
          const originalCall = () => createSafeFallback(
            () => original.renderCall?.(args, theme, { ...context, lastComponent: undefined }), fallback,
          );
          const normal = compact ? createSafeFallback(() => ownedCall, originalCall) : child;
          if (!grouped || Box === undefined) return normal;
          const groupedPair = pair ?? createPairState();
          context.state[pairKey] = groupedPair;
          const group = fallbackGroup(context.state, groupKey);
          updateGroupSnapshot(group, snapshotOf(theme, context, context.invalidate));
          groupedPair.groupHidden = (width) => groupResultHidden(group, width, group.snapshot?.expanded ?? false);
          const widget = createGroupWidget(Box, group);
          const adapter: PairGroupAdapter = {
            render: (width, call, factory) => {
              setFallbackFactory(group, factory);
              return widget.render(width, call);
            },
            handleMouse: (event, call) => widget.handleMouse(event, call),
          };
          return createGroupedPairCall(groupedPair, originalCall(), normal, adapter);
        } catch (error) {
          if (!compact) throw error;
          const safe = createSafeFallback(() => original.renderCall?.(args, theme, { ...context, lastComponent: undefined }), fallback);
          return grouped ? inset(safe, theme, context) : safe;
        }
      },
      renderResult(result: AgentToolResult<unknown>, options: ToolRenderResultOptions, theme: Theme, context: ResultContext) {
        const fallbackResult = (expanded = options.expanded) => createSafeFallback(
          () => original.renderResult?.(result, { ...options, expanded }, theme, { ...context, expanded, lastComponent: undefined }),
          () => new deps.Text(diagnosticText(result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n')), 0, 0),
        );
        const resultPair = (context.state[pairKey] ??= createPairState()) as PairState;
        const group = fallbackGroup(context.state, groupKey);
        updateGroupSnapshot(group, snapshotOf(theme, {
          outputPad: context.outputPad, isPartial: options.isPartial, isError: context.isError, expanded: options.expanded,
        }, context.invalidate));
        resultPair.groupHidden = (width) => groupResultHidden(group, width, options.expanded);
        resultPair.fallbackFactory = fallbackResult;
        const resultView = (component: PairRenderable, ctx: CardHostContext = context) => ({
          render: (width: number) => resultPair.groupHidden?.(width) === true ? [] : component.render(width),
          invalidate: () => component.invalidate?.(),
        });
        try {
          if (compact && result.content.some(block => block.type !== 'text')) throw new Error('Unsupported Write result');
          const write = getConfig().tools.write;
          const config = JSON.stringify(write);
          const themeKey = writeThemeRevision(theme);
          const themeRevision = () => writeThemeRevision(theme);
          const cached = context.state[cacheKey] as Cached | undefined;
          const runtime = viewportRuntime(context.state);
          if (runtime.finalized && options.isPartial && cached !== undefined && cached.isPartial === false) {
            if (cached.outputPad !== context.outputPad) {
              const wrapRows = insetRows(Box, cached.theme ?? theme, { ...context, isPartial: false, isError: cached.isError });
              cached.pairOptions = wrapRows === undefined ? undefined : { frameWidth: frameWidthFor(context.outputPad), wrapRows };
              cached.outputPad = context.outputPad;
            }
            resetPair(resultPair, cached.view, cached.pairOptions);
            return resultView(cached.gate, { ...context, isPartial: false, isError: cached.isError });
          }
          if (runtime.expanded !== options.expanded) {
            runtime.expanded = options.expanded;
            runtime.width = 0;
            runtime.height = 0;
            runtime.digits = 0;
          }
          const same = cached !== undefined
            && cached.content === result.content
            && cached.details === result.details
            && cached.expanded === options.expanded
            && cached.isPartial === options.isPartial
            && cached.isError === context.isError
            && cached.argsComplete === context.argsComplete
            && cached.args === context.args
            && cached.config === config
            && cached.themeKey === themeKey;
          if (same) {
            if (cached.outputPad !== context.outputPad) {
              const wrapRows = insetRows(Box, cached.theme ?? theme, { ...context, isPartial: cached.isPartial, isError: cached.isError });
              cached.pairOptions = wrapRows === undefined ? undefined : { frameWidth: frameWidthFor(context.outputPad), wrapRows };
              cached.outputPad = context.outputPad;
            }
            resetPair(resultPair, cached.view, cached.pairOptions);
            return resultView(cached.gate);
          }
          const model = adaptWrite({
            args: context.args,
            result: { content: result.content, details: result.details },
            options: { isPartial: options.isPartial, expanded: options.expanded, argsComplete: context.argsComplete },
            context: { isError: context.isError },
          });
          const { WriteView } = loadPiUi<typeof WriteViewModule>('@jackice/pi-ui/views/write');
          const { fromPiTheme } = loadPiUi<typeof ThemeModule>('@jackice/pi-ui/core/theme');
          if (model.language === undefined && model.path !== undefined) {
            const language = deps.getLanguageFromPath(model.path);
            if (language !== undefined) model.language = language;
          }
          const supportsViewport = typeof (WriteView.prototype as { viewportDraft?: unknown }).viewportDraft === 'function';
          const viewport = write.stableStreamingViewport && write.layout === 'omp' && supportsViewport && !runtime.finalized
            ? {
                previousHeight: (width: number) => (runtime.width === width ? runtime.height : 0),
                previousDigits: (width: number) => (runtime.width === width ? runtime.digits : 0),
              }
            : undefined;
          const resultConfig = {
            layout: write.layout,
            previewLines: write.previewLines,
            streamingPreviewLines: write.streamingPreviewLines,
            maxPreviewRows: write.maxPreviewRows,
            lineNumbers: write.lineNumbers,
            stableStreamingViewport: write.stableStreamingViewport,
            streamingViewportRows: write.streamingViewportRows,
            showPath: true,
            ...(viewport === undefined ? {} : { viewport }),
            ...(write.highlight ? { highlighter: (code: string, language?: string) => deps.highlightCode(code, language), themeRevision } : {}),
          };
          const view = new WriteView(fromPiTheme(theme), {
            model,
            expanded: options.expanded,
            config: resultConfig,
          });
          const pair = resultPair;
          const wrapRows = insetRows(Box, theme, { ...context, isPartial: options.isPartial, isError: context.isError });
          const pairOptions = wrapRows === undefined ? undefined : { frameWidth: frameWidthFor(context.outputPad), wrapRows };
          resetPair(pair, view, pairOptions);
          clearFallback(group);
          const content = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n').slice(0, 10_000);
          const fallback = () => new deps.Text(content.length === 0 ? 'Write result could not be rendered' : content, 0, 0);
          const recovery = compact ? fallbackResult() : undefined;
          const paired = createPairResult(pair, view, recovery ?? fallback, options.expanded);
          const base: PairRenderable = recovery === undefined ? paired : {
            render(width: number) {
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
          const generation = runtime.generation;
          const commit = (width: number) => {
            if (viewport === undefined || runtime.finalized || runtime.generation !== generation) return;
            const draft = readViewportDraft(view);
            const frameWidth = resolveGeometry(width, context.outputPad).frameWidth;
            if (draft !== undefined && draft.width === frameWidth) {
              runtime.width = frameWidth;
              runtime.height = draft.height;
              runtime.digits = draft.digits ?? 0;
            }
          };
          const gate: PairRenderable = {
            render(width: number) {
              if (pair.groupHidden?.(width) === true) return [];
              const rows = base.render(width);
              if (rows.length > 0 && pair.failedWidth !== width) commit(width);
              return rows;
            },
            invalidate: () => base.invalidate?.(),
            handleMouse: (event) => base.handleMouse?.(event),
          };
          if (!options.isPartial) {
            runtime.finalized = true;
            runtime.width = 0;
            runtime.height = 0;
            runtime.digits = 0;
            delete context.state[callKey];
          }
          context.state[cacheKey] = {
            content: result.content, details: result.details, expanded: options.expanded,
            isPartial: options.isPartial, isError: context.isError === true, argsComplete: context.argsComplete,
            args: context.args, config, themeKey, outputPad: context.outputPad, theme, view, pairOptions, gate,
          };
          return gate;
        } catch {
          // 失败时回退原生 renderer。
        }
        if (compact) {
          const pair = context.state[pairKey] as PairState | undefined;
          if (pair) {
            clearPair(pair);
          }
          delete context.state[cacheKey];
          return fallbackResult();
        }
        if (original.renderResult !== undefined) return fallbackResult();
        return undefined;
      },
    } as RendererPatch;

    function renderWriteCall(args: unknown, theme: Theme, context: { state: Record<PropertyKey, unknown>; argsComplete: boolean; isPartial: boolean; executionStarted?: boolean }): PairRenderable {
      const record = typeof args === 'object' && args !== null ? args as Record<string, unknown> : {};
      const path = typeof record.path === 'string' ? record.path : undefined;
      const themeKey = writeThemeRevision(theme);
      const themeRevision = () => writeThemeRevision(theme);
      const write = getConfig().tools.write;
      const layout = write.layout;
      const argsComplete = context.argsComplete === true;
      const executionStarted = context.executionStarted === true;
      const cardFirst = write.cardFirst !== false;
      const rawContent = typeof record.content === 'string' ? record.content : undefined;
      if (layout !== 'omp' && (argsComplete || !context.isPartial)) {
        return new deps.Container();
      }
      const pair = (context.state[pairKey] ??= createPairState()) as PairState;
      if (layout === 'omp' && rawContent === undefined && !cardFirst) {
        const text = new deps.Text(`write ${path ?? ''}`.trim(), 0, 0);
        return createPairCall(pair, text);
      }
      const runtime = viewportRuntime(context.state);
      const viewport = write.stableStreamingViewport && layout === 'omp'
        ? {
            previousHeight: (width: number) => (runtime.width === width ? runtime.height : 0),
            previousDigits: (width: number) => (runtime.width === width ? runtime.digits : 0),
          }
        : undefined;
      const visibleCall = (view: import('@jackice/pi-ui/views/write').WriteView): PairRenderable => {
        const paired = createPairCall(pair, view);
        if (viewport === undefined) return paired;
        return {
          render(width: number) {
            const rows = paired.render(width);
            if (rows.length > 0 && !runtime.finalized) {
              const draft = readViewportDraft(view);
              if (draft !== undefined && draft.width === width) {
                runtime.width = width;
                runtime.height = draft.height;
                runtime.digits = draft.digits ?? 0;
              }
            }
            return rows;
          },
          invalidate: () => paired.invalidate?.(),
          handleMouse: (event) => paired.handleMouse?.(event),
        };
      };
      const content = rawContent === undefined ? undefined : rawContent.replace(/\r\n/g, '\n');
      const config = JSON.stringify(write);
      const cached = context.state[callKey] as CachedCall | undefined;
      if (
        cached !== undefined
        && cached.path === (path ?? '')
        && cached.content === content
        && cached.argsComplete === argsComplete
        && cached.executionStarted === executionStarted
        && cached.config === config
        && cached.themeKey === themeKey
      ) {
        return layout === 'omp' ? visibleCall(cached.view) : cached.view;
      }
      const lineCount = content === undefined || content.length === 0
        ? undefined
        : content.endsWith('\n') ? content.split('\n').length - 1 : content.split('\n').length;
      const { WriteView } = loadPiUi<typeof WriteViewModule>('@jackice/pi-ui/views/write');
      const { fromPiTheme } = loadPiUi<typeof ThemeModule>('@jackice/pi-ui/core/theme');
      const supportsViewport = typeof (WriteView.prototype as { viewportDraft?: unknown }).viewportDraft === 'function';
      const stableCall = write.stableStreamingViewport && layout === 'omp' && supportsViewport;
      const phased = layout === 'omp' && (cardFirst || stableCall);
      const callConfig = {
        layout: write.layout,
        previewLines: write.previewLines,
        streamingPreviewLines: write.streamingPreviewLines,
        maxPreviewRows: write.maxPreviewRows,
        lineNumbers: write.lineNumbers,
        stableStreamingViewport: write.stableStreamingViewport,
        streamingViewportRows: write.streamingViewportRows,
        ...(viewport === undefined ? {} : { viewport }),
        ...(write.highlight ? { highlighter: (code: string, language?: string) => deps.highlightCode(code, language), themeRevision } : {}),
      };
      const view = new WriteView(fromPiTheme(theme), {
        model: {
          status: phased
            ? executionStarted ? 'running' : argsComplete ? 'pending' : 'streaming'
            : 'streaming',
          argsComplete: false,
          ...(path === undefined ? {} : { path }),
          ...(content === undefined ? {} : { content }),
          ...(lineCount === undefined ? {} : { lineCount }),
        },
        expanded: false,
        config: callConfig,
      });
      context.state[callKey] = { path: path ?? '', content, argsComplete, executionStarted, config, themeKey, view };
      return layout === 'omp' ? visibleCall(view) : view;
    }
  };
}
