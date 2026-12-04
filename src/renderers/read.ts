import type { AgentToolResult, Theme, ToolRenderResultOptions } from '@earendil-works/pi-coding-agent';
import type * as ReadViewModule from '@jackice/pi-ui/views/read';
import type * as ThemeModule from '@jackice/pi-ui/core/theme';

import { insetWrite, writeDiagnostic, writeFallback, type WriteBox, type WriteInsetContext } from '../integration/compact-write.js';
import { adaptRead } from '../adapters/read.js';
import { DEFAULT_CONFIG, type ToolUiConfig } from '../config.js';
import { loadPiUi } from '../integration/pi-ui-lazy.js';
import type { RendererLike, RendererPatch } from '../integration/resolver.js';
import { createPairCall, createPairResult, createPairState, resetPair, type PairRenderable, type PairState } from '../integration/slot-pair.js';

interface ResultContext {
  state: Record<PropertyKey, unknown>;
  args: unknown;
  toolCallId: string;
  isError?: boolean;
}

const cacheKey = Symbol('pi-tool-ui-read');
const pairKey = Symbol('pi-tool-ui-read-pair');

interface Cached {
  content: unknown;
  details: unknown;
  expanded: boolean;
  isError: boolean;
  args: unknown;
  config: string;
  theme: Theme;
  view: import('@jackice/pi-ui/views/read').ReadView;
  gate: PairRenderable;
}

export interface ReadDeps {
  Box?: WriteBox;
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

export function createReadFactory(getConfig: () => ToolUiConfig = () => DEFAULT_CONFIG, deps: ReadDeps = defaultReadDeps): (original: RendererLike) => RendererPatch {
  return (original) => {
    const Box = deps.Box;
    if (Box === undefined || original.renderShell === 'self' || getConfig().tools.read.layout !== 'omp') return createPatch(original, false);
    const patch = createPatch(original, true);
    const wrap = (fn: (...args: unknown[]) => unknown) => (...args: unknown[]) => {
      const theme = args.at(-2) as Theme;
      const context = args.at(-1) as WriteInsetContext & { lastComponent?: PairRenderable };
      const child = fn(...args.slice(0, -1), { ...context, lastComponent: undefined }) as PairRenderable | undefined;
      if (!child) return child;
      return insetWrite(Box, child, theme, context);
    };
    return {
      renderShell: 'self',
      renderCall: wrap(patch.renderCall!),
      renderResult: wrap(patch.renderResult!),
    };
  };

  function createPatch(original: RendererLike, compact: boolean): RendererPatch {
    return {
    renderCall(args: unknown, theme: Theme, context: { state: Record<PropertyKey, unknown> }) {
      const record = typeof args === 'object' && args !== null ? args as Record<string, unknown> : {};
      const path = typeof record.path === 'string' ? record.path : '';
      const layout = getConfig().tools.read.layout;
      if (IMAGE_EXTENSION.test(path)) {
        if (!compact) return original.renderCall?.(args, theme, context);
        return writeFallback(
          () => original.renderCall?.(args, theme, context),
          () => new deps.Text(writeDiagnostic(`read ${path}`, 'Read'), 0, 0),
        );
      }
      if (layout !== 'omp') return new deps.Container();
      const pair = (context.state[pairKey] ??= createPairState()) as PairState;
      const text = new deps.Text(path.length === 0 ? 'read' : `read ${path}`, 0, 0);
      return createPairCall(pair, text);
    },
    renderResult(result: AgentToolResult<unknown>, options: ToolRenderResultOptions, theme: Theme, context: ResultContext) {
      const recover = () => writeFallback(
        () => original.renderResult?.(result, options, theme, { ...context, lastComponent: undefined }),
        () => new deps.Text(writeDiagnostic(result.content.flatMap(block => block.type === 'text' ? [block.text] : []).join('\n'), 'Read'), 0, 0),
      );
      const clearPair = () => {
        const pair = context.state[pairKey] as PairState | undefined;
        if (pair) {
          pair.resultView = undefined;
          pair.prepared = undefined;
          pair.failedWidth = undefined;
        }
        delete context.state[cacheKey];
      };
      if (result.content.some((block) => block.type === 'image')) {
        if (compact) {
          clearPair();
          return recover();
        }
        return original.renderResult?.(result, options, theme, context);
      }
      try {
        const read = getConfig().tools.read;
        const config = JSON.stringify(read);
        const cached = context.state[cacheKey] as Cached | undefined;
        const same = cached !== undefined
          && cached.content === result.content
          && cached.details === result.details
          && cached.expanded === options.expanded
          && cached.isError === context.isError
          && cached.args === context.args
          && cached.config === config
          && cached.theme === theme;
        if (same) return cached.gate;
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
        const pair = (context.state[pairKey] ??= createPairState()) as PairState;
        resetPair(pair, view);
        const content = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n').slice(0, 10_000);
        const fallback = () => new deps.Text(content.length === 0 ? 'Read result could not be rendered' : content, 0, 0);
        const recovery = compact ? recover() : undefined;
        const paired = createPairResult(pair, view, recovery ?? fallback);
        const gate = recovery === undefined ? paired : {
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
        context.state[cacheKey] = {
          content: result.content, details: result.details, expanded: options.expanded,
          isError: context.isError === true, args: context.args, config, theme, view, gate,
        };
        return gate;
      } catch {
        // 失败回退原生 renderer。
      }
      if (compact) {
        clearPair();
        return recover();
      }
      return original.renderResult?.(result, options, theme, context);
    },
    } as RendererPatch;
  }
}
