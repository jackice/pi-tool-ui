import type { AgentToolResult, Theme, ToolRenderResultOptions } from '@earendil-works/pi-coding-agent';
import type * as BashViewModule from '@jackice/pi-ui/views/bash';
import type * as ThemeModule from '@jackice/pi-ui/core/theme';

import { adaptBash } from '../adapters/bash.js';
import { DEFAULT_CONFIG, type ToolUiConfig } from '../config.js';
import { loadPiUi } from '../integration/pi-ui-lazy.js';
import type { RendererLike, RendererPatch } from '../integration/resolver.js';
import { createOwnedRowsWrapper, frameWidthFor, resolveGeometry, resolveShellPlan, wrapOwnedCard, type BoxCtor, type ShellPlan } from '../integration/card-host.js';
import { clearFallback, createGroupWidget, fallbackGroup, groupResultHidden, setFallbackFactory, snapshotOf, updateGroupSnapshot } from '../integration/fallback-group.js';
import { createSafeFallback } from '../integration/renderer-fallback.js';
import { clearPair, createGroupedPairCall, createPairCall, createPairResult, createPairState, resetPair, type PairRenderable, type PairGroupAdapter, type PairState } from '../integration/slot-pair.js';
import type { BashAnimation } from '../integration/bash-animation.js';

interface ResultContext {
  state: Record<PropertyKey, unknown>;
  args: unknown;
  toolCallId: string;
  durationMs?: number;
  cwd?: string;
  isError?: boolean;
  lastComponent?: unknown;
  outputPad?: number;
  isPartial?: boolean;
  expanded?: boolean;
  invalidate?: () => void;
}

const cacheKey = Symbol('pi-tool-ui-bash');
const pairKey = Symbol('pi-tool-ui-bash-pair');
const groupKey = Symbol('pi-tool-ui-bash-group');
const viewportKey = Symbol('pi-tool-ui-bash-viewport');

interface BashViewportRuntime {
  width: number;
  height: number;
  expanded: boolean;
  finalized: boolean;
}

interface ViewportDraft {
  width: number;
  height: number;
}

function readViewportDraft(view: import('@jackice/pi-ui/views/bash').BashView): ViewportDraft | undefined {
  const candidate = view as { viewportDraft?: () => ViewportDraft };
  return typeof candidate.viewportDraft === 'function' ? candidate.viewportDraft() : undefined;
}

function bashViewportRuntime(state: Record<PropertyKey, unknown>): BashViewportRuntime {
  return (state[viewportKey] ??= {
    width: 0,
    height: 0,
    expanded: false,
    finalized: false,
  }) as BashViewportRuntime;
}

interface Cached {
  content: unknown;
  details: unknown;
  expanded: boolean;
  isPartial: boolean;
  isError: boolean;
  durationMs: number | undefined;
  args: unknown;
  config: string;
  outputPad: number | undefined;
  theme: Theme;
  pairOptions?: import('../integration/slot-pair.js').ResetPairOptions;
  view: PairRenderable;
  gate: ReturnType<typeof createPairResult>;
  refresh?: (invalidate: (() => void) | undefined, geometryChanged: boolean) => void;
}

export interface BashDeps {
  Box?: new (paddingX: number, paddingY: number, background?: (line: string) => string) => PairRenderable & { addChild(child: PairRenderable): void; setPaddingX(padding: number): void };
  highlightCode: (code: string, language?: string) => readonly string[];
  Text: new (text: string, paddingX: number, paddingY: number) => { render(width: number): readonly string[]; invalidate?(): void };
  animation?: BashAnimation;
}

export const defaultBashDeps: BashDeps = {
  highlightCode: () => [],
  Text: class { constructor(public text: string) {} render() { return [this.text]; } } as never,
};

export function createBashFactory(getConfig: () => ToolUiConfig = () => DEFAULT_CONFIG, deps: BashDeps = defaultBashDeps): (original: RendererLike, plan?: ShellPlan) => RendererPatch {
  return (original, supplied) => {
    const Box = deps.Box;
    const plan = supplied ?? resolveShellPlan('bash', getConfig().tools.bash.layout, original.renderShell);
    const compact = Box !== undefined && plan.omp && plan.effective === 'self';
    const grouped = compact && plan.original === 'default';
    const inset = (child: PairRenderable, theme: Theme, context: { outputPad?: number; isPartial?: boolean; isError?: boolean }) =>
      compact && Box !== undefined ? wrapOwnedCard(Box as BoxCtor, child, theme, context) : child;
    const pairCall = (pair: PairState, raw: PairRenderable, theme: Theme, groupCall: PairRenderable | undefined,
      context: { state: Record<PropertyKey, unknown>; outputPad?: number; isPartial?: boolean; isError?: boolean; expanded?: boolean; invalidate?: () => void }) => {
      const normal = createPairCall(pair, inset(raw, theme, context));
      if (!grouped || Box === undefined) return normal;
      const group = fallbackGroup(context.state, groupKey);
      updateGroupSnapshot(group, snapshotOf(theme, context, context.invalidate));
      pair.groupHidden = (width) => groupResultHidden(group, width, group.snapshot?.expanded ?? false);
      const widget = createGroupWidget(Box as BoxCtor, group);
      const adapter: PairGroupAdapter = {
        render: (width, call, factory) => {
          setFallbackFactory(group, factory);
          return widget.render(width, call);
        },
        handleMouse: (event, call) => widget.handleMouse(event, call),
      };
      const guarded = groupCall ?? createSafeFallback(() => raw, () => new deps.Text('bash', 0, 0));
      return createGroupedPairCall(pair, guarded, normal, adapter);
    };
    return {
      ...(compact ? { renderShell: 'self' as const } : {}),
      ...(getConfig().tools.bash.layout === 'omp' ? {
        renderCall(args: unknown, theme: Theme, context: { state: Record<PropertyKey, unknown>; argsComplete?: boolean; executionStarted?: boolean; cwd?: string; outputPad?: number; isPartial?: boolean; isError?: boolean; lastComponent?: unknown }) {
          // 长期保留的回退闭包不能通过宿主上下文持有上一帧。
          if (compact && context.lastComponent !== undefined) context = { ...context, lastComponent: undefined };
          const command = commandFrom(args);
          const bash = getConfig().tools.bash;
          if (bash.cardFirst !== false) {
            try {
              const { BashView } = loadPiUi<typeof BashViewModule>('@jackice/pi-ui/views/bash');
              const { fromPiTheme } = loadPiUi<typeof ThemeModule>('@jackice/pi-ui/core/theme');
              const pair = (context.state[pairKey] ??= createPairState()) as PairState;
              const view = new BashView(fromPiTheme(theme), {
                model: {
                  status: context.executionStarted === true
                    ? 'running'
                    : context.argsComplete === true ? 'pending' : 'streaming',
                  ...(command.length === 0 ? {} : { command }),
                  output: '',
                  ...(context.cwd === undefined ? {} : { cwd: context.cwd, cwdKind: 'session' as const }),
                },
                expanded: false,
                showCommand: true,
                config: {
                  layout: 'omp',
                  commandRows: bash.command.previewRows,
                  outputRows: bash.output.previewRows,
                  ansi: bash.output.ansi,
                  showTruncation: bash.output.showTruncation,
                  showFullOutputPath: bash.output.showFullOutputPath,
                  showDuration: bash.showDuration,
                  showCwd: bash.showCwd,
                  ...(bash.command.highlight ? { highlight: (code: string, language?: string) => deps.highlightCode(code, language || 'bash') } : {}),
                },
              });
              const originalCall = createSafeFallback(() => original.renderCall?.(args, theme, context), () => new deps.Text('bash', 0, 0));
              return pairCall(pair, view, theme, originalCall, context);
            } catch {
              // Card First 失败时回退到原有首帧策略，保留输入。
            }
          }
          const text = new deps.Text(command.length === 0 ? 'bash' : `$ ${command}`, 0, 0);
          if (command.length === 0) {
            // 关闭 cardFirst 时保持旧首帧：稳定本地占位，不让下游空命令渲染成 `$ `。
            return inset(text, theme, context);
          }
          const pair = (context.state[pairKey] ??= createPairState()) as PairState;
          return inset(createPairCall(pair, text), theme, context);
        },
      } : {}),
      renderResult(result: AgentToolResult<unknown>, options: ToolRenderResultOptions, theme: Theme, context: ResultContext) {
        if (compact && context.lastComponent !== undefined) context = { ...context, lastComponent: undefined };
        try {
          if (compact && (!commandFrom(context.args) || result.content.some((block) => block.type !== 'text'))) {
            throw new Error('Unsupported Bash card input');
          }
          const bash = getConfig().tools.bash;
          const config = JSON.stringify(bash);
          const cached = context.state[cacheKey] as Cached | undefined;
          const runtime = bashViewportRuntime(context.state);
          if (runtime.finalized && options.isPartial && cached !== undefined && cached.isPartial === false) {
            return cached.gate;
          }
          if (runtime.expanded !== options.expanded) {
            runtime.expanded = options.expanded;
            runtime.width = 0;
            runtime.height = 0;
          }
          const same = cached !== undefined
            && cached.content === result.content
            && cached.details === result.details
            && cached.expanded === options.expanded
            && cached.isPartial === options.isPartial
            && cached.isError === (context.isError === true)
            && cached.durationMs === context.durationMs
            && cached.args === context.args
            && cached.config === config
            && cached.theme === theme;
          if (same) {
            cached.refresh?.(context.invalidate, cached.outputPad !== context.outputPad);
            if (cached.outputPad !== context.outputPad) {
              const pair = (context.state[pairKey] ??= createPairState()) as PairState;
              const wrapRows = compact && Box !== undefined
                ? createOwnedRowsWrapper(Box as BoxCtor, cached.theme, { ...context, isPartial: cached.isPartial, isError: cached.isError })
                : undefined;
              resetPair(pair, cached.view, wrapRows === undefined ? undefined : { frameWidth: frameWidthFor(context.outputPad), wrapRows });
              cached.outputPad = context.outputPad;
            }
            return cached.gate;
          }
          const model = adaptBash({
            args: context.args,
            result: { content: result.content, details: result.details },
            options: { isPartial: options.isPartial, expanded: options.expanded },
            context: { isError: context.isError, durationMs: context.durationMs, cwd: context.cwd },
          });
          const { BashView } = loadPiUi<typeof BashViewModule>('@jackice/pi-ui/views/bash');
          const { fromPiTheme } = loadPiUi<typeof ThemeModule>('@jackice/pi-ui/core/theme');
          const supportsViewport = typeof (BashView.prototype as { viewportDraft?: unknown }).viewportDraft === 'function';
          const viewport = bash.stableStreamingViewport && bash.layout === 'omp' && supportsViewport && !runtime.finalized
            ? { previousHeight: (width: number) => (runtime.width === width ? runtime.height : 0) }
            : undefined;
          const viewConfig = {
            layout: bash.layout,
            commandRows: bash.command.previewRows,
            outputRows: bash.output.previewRows,
            ansi: bash.output.ansi,
            showTruncation: bash.output.showTruncation,
            showFullOutputPath: bash.output.showFullOutputPath,
            showDuration: bash.showDuration,
            showCwd: bash.showCwd,
            stableStreamingViewport: bash.stableStreamingViewport,
            streamingViewportRows: bash.streamingViewportRows,
            ...(viewport === undefined ? {} : { viewport }),
            ...(compact && bash.runningAnimation ? { prepareRunningGlyph: true } : {}),
            ...(bash.command.highlight ? { highlight: (code: string, language?: string) => deps.highlightCode(code, language || 'bash') } : {}),
          };
          const view = new BashView(fromPiTheme(theme), {
            model,
            expanded: options.expanded,
            showCommand: bash.layout === 'omp',
            config: viewConfig,
          });
          if (bash.layout !== 'omp') {
            context.state[cacheKey] = {
              content: result.content, details: result.details, expanded: options.expanded,
              isPartial: options.isPartial, isError: context.isError === true, durationMs: context.durationMs,
              args: context.args, config, theme, view, gate: view,
            };
            return view;
          }
          const pair = (context.state[pairKey] ??= createPairState()) as PairState;
          const wrapRows = compact && Box !== undefined ? createOwnedRowsWrapper(Box as BoxCtor, theme, { ...context, isPartial: options.isPartial, isError: context.isError }) : undefined;
          const pairOptions = wrapRows === undefined ? undefined : { frameWidth: frameWidthFor(context.outputPad), wrapRows };
          resetPair(pair, view, pairOptions);
          const content = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n').slice(0, 10_000);
          const fallback = compact
            ? createDownstreamFallback(original, result, options, theme, context, deps)
            : () => new deps.Text(['$ ' + (commandFrom(context.args) || 'bash'), content].filter(Boolean).join('\n'), 0, 0);
          pair.fallbackFactory = (expanded) => createDownstreamFallback(original, result, { ...options, expanded }, theme, { ...context, expanded }, deps);
          const group = fallbackGroup(context.state, groupKey);
          updateGroupSnapshot(group, snapshotOf(theme, { outputPad: context.outputPad, isPartial: options.isPartial, isError: context.isError, expanded: options.expanded }, context.invalidate));
          clearFallback(group);
          const paired = createPairResult(pair, view, fallback, options.expanded);
          const inner = compact ? {
            render(width: number) {
              if (pair.groupHidden?.(width) === true) return [];
              return pair.resultView === undefined || pair.failedWidth === width
                ? (fallback as PairRenderable).render(width)
                : paired.render(width);
            },
            invalidate() {
              try {
                paired.invalidate?.();
              } catch {
                pair.resultView = undefined;
              }
              (fallback as PairRenderable).invalidate?.();
            },
          } : paired;
          const commit = (width: number) => {
            if (viewport === undefined || runtime.finalized) return;
            const draft = readViewportDraft(view);
            const frameWidth = resolveGeometry(width, context.outputPad).frameWidth;
            if (draft !== undefined && draft.width === frameWidth) {
              runtime.width = frameWidth;
              runtime.height = draft.height;
            }
          };
          const glyphView = view as typeof view & { renderRunningGlyph?: (width: number, glyph: string) => readonly string[] | undefined };
          const animation = compact && bash.runningAnimation && model.status === 'running' &&
            options.isPartial && typeof glyphView.renderRunningGlyph === 'function' ? deps.animation : undefined;
          let invalidate = context.invalidate;
          let animationInvalidate = false;
          let presented: { base: readonly string[]; width: number; glyph: string; rows: readonly string[] } | undefined;
          const detach = () => {
            presented = undefined;
            animation?.detach(context.toolCallId);
          };
          const prepare = (unicode: string, ascii: string): boolean | undefined => {
            const decision = pair.decision;
            if (!invalidate || decision?.kind !== 'ready' || pair.resultView !== view || pair.groupHidden?.(decision.width)) return undefined;
            const glyph = bash.runningAnimation === 'ascii' ? ascii : unicode;
            if (presented?.glyph === glyph && presented.base === decision.rows) return false;
            const frame = pair.frameWidth?.(decision.width) ?? decision.width;
            const patched = glyphView.renderRunningGlyph?.(frame, glyph) ??
              (glyph === ascii ? undefined : glyphView.renderRunningGlyph?.(frame, ascii));
            if (!patched) return undefined;
            const wrap = pair.wrapRows;
            let rows = patched;
            if (wrap) {
              const footer = patched.at(-1);
              if (footer === undefined || patched.length !== decision.rows.length) return undefined;
              const wrapped = wrap([footer], decision.width);
              if (wrapped.length !== 1) return undefined;
              const next = decision.rows.slice();
              next[next.length - 1] = wrapped[0]!;
              rows = next;
            }
            presented = { base: decision.rows, width: decision.width, glyph, rows };
            return true;
          };
          const draw = (unicode: string, ascii: string) => {
            const changed = prepare(unicode, ascii);
            if (changed === undefined) return false;
            if (!changed) return true;
            animationInvalidate = true;
            try { invalidate?.(); } finally { animationInvalidate = false; }
            return true;
          };
          const gate: PairRenderable = animation === undefined && viewport === undefined ? inner : {
            render(width: number) {
              if (presented?.width === width && pair.decision?.kind === 'ready' && pair.decision.rows === presented.base &&
                  !pair.groupHidden?.(width)) return presented.rows;
              const rows = inner.render(width);
              if (rows.length > 0 && pair.decision?.kind === 'ready' && pair.failedWidth !== width) {
                commit(width);
                if (animation) {
                  const frame = animation.current(context.toolCallId);
                  if (frame && prepare(...frame) !== undefined && presented) {
                    animation.attach(context.toolCallId, draw);
                    return presented.rows;
                  }
                  detach();
                }
              } else detach();
              return rows;
            },
            invalidate() {
              if (animationInvalidate) return;
              detach();
              inner.invalidate?.();
            },
          };
          if (!options.isPartial) {
            runtime.finalized = true;
            runtime.width = 0;
            runtime.height = 0;
          }
          context.state[cacheKey] = {
            content: result.content, details: result.details, expanded: options.expanded,
            isPartial: options.isPartial, isError: context.isError === true, durationMs: context.durationMs,
            args: context.args, config, outputPad: context.outputPad, theme, view, gate, pairOptions,
            ...(animation === undefined ? {} : { refresh(next: (() => void) | undefined, geometryChanged: boolean) {
              invalidate = next;
              if (geometryChanged) detach();
            } }),
          };
          return gate;
        } catch {
          // 适配或渲染失败时交还原生 renderer。
        }
        if (compact) {
          deps.animation?.detach(context.toolCallId);
          const pair = context.state[pairKey] as PairState | undefined;
          if (pair) {
            clearPair(pair);
          }
          delete context.state[cacheKey];
          return createDownstreamFallback(original, result, options, theme, context, deps);
        }
        if (original.renderResult !== undefined) return createDownstreamFallback(original, result, options, theme, context, deps);
        return undefined;
      },
    } as RendererPatch;
  };
}

function createDownstreamFallback(
  original: RendererLike,
  result: AgentToolResult<unknown>,
  options: ToolRenderResultOptions,
  theme: Theme,
  context: ResultContext,
  deps: BashDeps,
): PairRenderable {
  return guardBashFallback(
    () => original.renderResult?.(result, options, theme, { ...context, lastComponent: undefined }) as PairRenderable | undefined,
    () => {
      const content = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n');
      const limited = content.slice(0, 10_000);
      let preview: string;
      try {
        const { sanitizeLine } = loadPiUi<typeof import('@jackice/pi-ui')>('@jackice/pi-ui');
        preview = sanitizeLine(limited);
      } catch {
        // The component library itself may be unavailable. Remove terminal controls before displaying plain text.
        // eslint-disable-next-line no-control-regex -- Plain fallback must remove terminal controls.
        preview = limited.replace(/[\x00-\x09\x0B-\x1F\x7F-\x9F]/g, '');
      }
      if (content.length > limited.length) preview += '\n[Bash display preview truncated]';
      return new deps.Text(preview || 'Bash result could not be rendered', 0, 0);
    },
  );
}

function guardBashFallback(createDownstream: () => PairRenderable | undefined, createText: () => PairRenderable): PairRenderable {
  let component: PairRenderable | undefined;
  let triedDownstream = false;
  let text: PairRenderable | undefined;
  return {
    render(width) {
      try {
        if (!triedDownstream) {
          triedDownstream = true;
          component = createDownstream();
        }
        if (component) return component.render(width);
      } catch {
        component = undefined;
      }
      text ??= createText();
      return text.render(width);
    },
    invalidate() {
      try {
        component?.invalidate?.();
      } catch {
        component = undefined;
      }
      text?.invalidate?.();
    },
  };
}

function commandFrom(args: unknown): string {
  if (typeof args !== 'object' || args === null) return '';
  const command = (args as Record<string, unknown>).command;
  return typeof command === 'string' ? command : '';
}

export const bashFactory = createBashFactory();
