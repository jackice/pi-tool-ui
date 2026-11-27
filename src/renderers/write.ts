import type { AgentToolResult, Theme, ToolRenderResultOptions } from '@earendil-works/pi-coding-agent';
import type * as WriteViewModule from '@jackice/pi-ui/views/write';
import type * as ThemeModule from '@jackice/pi-ui/core/theme';

import { adaptWrite } from '../adapters/write.js';
import { DEFAULT_CONFIG, type ToolUiConfig } from '../config.js';
import { loadPiUi } from '../integration/pi-ui-lazy.js';
import type { RendererLike, RendererPatch } from '../integration/resolver.js';
import { createPairCall, createPairResult, createPairState, resetPair, type PairRenderable, type PairState } from '../integration/slot-pair.js';

interface ResultContext {
  state: Record<PropertyKey, unknown>;
  args: unknown;
  toolCallId: string;
  argsComplete: boolean;
  isError?: boolean;
}

const cacheKey = Symbol('pi-tool-ui-write');
const callKey = Symbol('pi-tool-ui-write-call');
const pairKey = Symbol('pi-tool-ui-write-pair');

interface CachedCall {
  path: string;
  content: string | undefined;
  config: string;
  themeKey: string;
  view: import('@jackice/pi-ui/views/write').WriteView;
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
  view: import('@jackice/pi-ui/views/write').WriteView;
  gate: PairRenderable;
}

export function writeThemeRevision(theme: Theme): string {
  return `${theme.name ?? ''}:${theme.appearance}:${JSON.stringify(theme.colors)}`;
}

export interface WriteDeps {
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

export function createWriteFactory(getConfig: () => ToolUiConfig = () => DEFAULT_CONFIG, deps: WriteDeps = defaultWriteDeps): (original: RendererLike) => RendererPatch {
  return (original) => ({
    renderCall(args: unknown, theme: Theme, context: { state: Record<PropertyKey, unknown>; argsComplete: boolean; isPartial: boolean }) {
      const record = typeof args === 'object' && args !== null ? args as Record<string, unknown> : {};
      const path = typeof record.path === 'string' ? record.path : undefined;
      const themeKey = theme.fg('text', 'x');
      const themeRevision = () => writeThemeRevision(theme);
      const layout = getConfig().tools.write.layout;
      const rawContent = typeof record.content === 'string' ? record.content : undefined;
      if (layout !== 'omp' && (context.argsComplete || !context.isPartial)) {
        return new deps.Container();
      }
      const pair = (context.state[pairKey] ??= createPairState()) as PairState;
      if (layout === 'omp' && rawContent === undefined) {
        const text = new deps.Text(`write ${path ?? ''}`.trim(), 0, 0);
        return createPairCall(pair, text);
      }
      const content = rawContent === undefined ? undefined : rawContent.replace(/\r\n/g, '\n');
      const write = getConfig().tools.write;
      const config = JSON.stringify(write);
      const cached = context.state[callKey] as CachedCall | undefined;
      if (cached !== undefined && cached.path === (path ?? '') && cached.content === content && cached.config === config && cached.themeKey === themeKey) {
        return layout === 'omp' ? createPairCall(pair, cached.view) : cached.view;
      }
      const lineCount = content === undefined || content.length === 0
        ? undefined
        : content.endsWith('\n') ? content.split('\n').length - 1 : content.split('\n').length;
      const { WriteView } = loadPiUi<typeof WriteViewModule>('@jackice/pi-ui/views/write');
      const { fromPiTheme } = loadPiUi<typeof ThemeModule>('@jackice/pi-ui/core/theme');
      const callConfig = {
        layout: write.layout,
        previewLines: write.previewLines,
        streamingPreviewLines: write.streamingPreviewLines,
        maxPreviewRows: write.maxPreviewRows,
        lineNumbers: write.lineNumbers,
        ...(write.highlight ? { highlighter: (code: string, language?: string) => deps.highlightCode(code, language), themeRevision } : {}),
      };
      const view = new WriteView(fromPiTheme(theme), {
        model: {
          status: 'streaming',
          argsComplete: false,
          ...(path === undefined ? {} : { path }),
          ...(content === undefined ? {} : { content }),
          ...(lineCount === undefined ? {} : { lineCount }),
        },
        expanded: false,
        config: callConfig,
      });
      context.state[callKey] = { path: path ?? '', content, config, themeKey, view };
      return layout === 'omp' ? createPairCall(pair, view) : view;
    },
    renderResult(result: AgentToolResult<unknown>, options: ToolRenderResultOptions, theme: Theme, context: ResultContext) {
      try {
        const write = getConfig().tools.write;
        const config = JSON.stringify(write);
        const themeKey = theme.fg('text', 'x');
        const themeRevision = () => writeThemeRevision(theme);
        const cached = context.state[cacheKey] as Cached | undefined;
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
        if (same) return cached.gate;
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
        const resultConfig = {
          layout: write.layout,
          previewLines: write.previewLines,
          streamingPreviewLines: write.streamingPreviewLines,
          maxPreviewRows: write.maxPreviewRows,
          lineNumbers: write.lineNumbers,
          showPath: true,
          ...(write.highlight ? { highlighter: (code: string, language?: string) => deps.highlightCode(code, language), themeRevision } : {}),
        };
        const view = new WriteView(fromPiTheme(theme), {
          model,
          expanded: options.expanded,
          config: resultConfig,
        });
        const pair = (context.state[pairKey] ??= createPairState()) as PairState;
        resetPair(pair, view);
        const content = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n').slice(0, 10_000);
        const fallback = () => new deps.Text(content.length === 0 ? 'Write result could not be rendered' : content, 0, 0);
        const gate = createPairResult(pair, view, fallback);
        context.state[cacheKey] = {
          content: result.content, details: result.details, expanded: options.expanded,
          isPartial: options.isPartial, isError: context.isError === true, argsComplete: context.argsComplete,
          args: context.args, config, themeKey, view, gate,
        };
        return gate;
      } catch {
        // 失败时回退原生 renderer。
      }
      if (original.renderResult !== undefined) return original.renderResult(result, options, theme, context);
      return undefined;
    },
  } as RendererPatch);
}
