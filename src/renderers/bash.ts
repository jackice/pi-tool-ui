import type { AgentToolResult, Theme, ToolRenderResultOptions } from '@earendil-works/pi-coding-agent';
import type * as BashViewModule from '@jackice/pi-ui/views/bash';
import type * as ThemeModule from '@jackice/pi-ui/core/theme';

import { adaptBash } from '../adapters/bash.js';
import { DEFAULT_CONFIG, type ToolUiConfig } from '../config.js';
import { loadPiUi } from '../integration/pi-ui-lazy.js';
import type { RendererLike, RendererPatch } from '../integration/resolver.js';
import { createPairCall, createPairResult, createPairState, resetPair, type PairRenderable, type PairState } from '../integration/slot-pair.js';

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
}

const cacheKey = Symbol('pi-tool-ui-bash');
const pairKey = Symbol('pi-tool-ui-bash-pair');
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
  theme: Theme;
  view: import('@jackice/pi-ui/views/bash').BashView;
  gate: ReturnType<typeof createPairResult>;
}

export interface BashDeps {
  Box?: new (paddingX: number, paddingY: number, background?: (line: string) => string) => PairRenderable & { addChild(child: PairRenderable): void; setPaddingX(padding: number): void };
  highlightCode: (code: string, language?: string) => readonly string[];
  Text: new (text: string, paddingX: number, paddingY: number) => { render(width: number): readonly string[]; invalidate?(): void };
}

export const defaultBashDeps: BashDeps = {
  highlightCode: () => [],
  Text: class { constructor(public text: string) {} render() { return [this.text]; } } as never,
};

export function createBashFactory(getConfig: () => ToolUiConfig = () => DEFAULT_CONFIG, deps: BashDeps = defaultBashDeps): (original: RendererLike) => RendererPatch {
  return (original) => {
    const Box = deps.Box;
    const compact = Box !== undefined && original.renderShell !== 'self' && getConfig().tools.bash.layout === 'omp';
    const inset = (child: PairRenderable, theme: Theme, context: { outputPad?: number; isPartial?: boolean; isError?: boolean }) => {
      if (!compact || Box === undefined) return child;
      const background = context.isPartial ? 'toolPendingBg' : context.isError ? 'toolErrorBg' : 'toolSuccessBg';
      const outputPad = context.outputPad ?? 0;
      let appliedPad = outputPad;
      const box = new Box(outputPad, 0, (line) => theme.bg(background, line));
      box.addChild({ render: (width) => child.render(width), invalidate: () => child.invalidate?.() });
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
      };
    };
    return {
      ...(compact ? { renderShell: 'self' as const } : {}),
      ...(getConfig().tools.bash.layout === 'omp' ? {
        renderCall(args: unknown, theme: Theme, context: { state: Record<PropertyKey, unknown>; argsComplete?: boolean; executionStarted?: boolean; cwd?: string; outputPad?: number; isPartial?: boolean; isError?: boolean }) {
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
              return inset(createPairCall(pair, view), theme, context);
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
        try {
          if (compact && (!commandFrom(context.args) || result.content.some((block) => block.type !== 'text'))) {
            throw new Error('Unsupported Bash card input');
          }
          const bash = getConfig().tools.bash;
          const config = JSON.stringify(bash);
          const cached = context.state[cacheKey] as Cached | undefined;
          const runtime = bashViewportRuntime(context.state);
          if (runtime.finalized && options.isPartial && cached !== undefined && cached.isPartial === false) {
            return inset(cached.gate, theme, { ...context, isPartial: false, isError: cached.isError });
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
            && cached.isError === context.isError
            && cached.durationMs === context.durationMs
            && cached.args === context.args
            && cached.config === config
            && cached.theme === theme;
          if (same) return inset(cached.gate, theme, context);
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
          resetPair(pair, view);
          const content = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n').slice(0, 10_000);
          const fallback = compact
            ? createDownstreamFallback(original, result, options, theme, context, deps)
            : () => new deps.Text(['$ ' + (commandFrom(context.args) || 'bash'), content].filter(Boolean).join('\n'), 0, 0);
          const paired = createPairResult(pair, view, fallback);
          const inner = compact ? {
            render(width: number) {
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
            if (draft !== undefined && draft.width === width) {
              runtime.width = width;
              runtime.height = draft.height;
            }
          };
          const gate: PairRenderable = viewport === undefined ? inner : {
            render(width: number) {
              const rows = inner.render(width);
              if (rows.length > 0 && pair.failedWidth !== width) commit(width);
              return rows;
            },
            invalidate: () => inner.invalidate?.(),
          };
          if (!options.isPartial) {
            runtime.finalized = true;
            runtime.width = 0;
            runtime.height = 0;
          }
          context.state[cacheKey] = {
            content: result.content, details: result.details, expanded: options.expanded,
            isPartial: options.isPartial, isError: context.isError === true, durationMs: context.durationMs,
            args: context.args, config, theme, view, gate,
          };
          return inset(gate, theme, context);
        } catch {
          // 适配或渲染失败时交还原生 renderer。
        }
        if (compact) {
          const pair = context.state[pairKey] as PairState | undefined;
          if (pair) {
            pair.resultView = undefined;
            pair.prepared = undefined;
            pair.failedWidth = undefined;
          }
          delete context.state[cacheKey];
          return inset(createDownstreamFallback(original, result, options, theme, context, deps), theme, context);
        }
        if (original.renderResult !== undefined) return original.renderResult(result, options, theme, context);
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
