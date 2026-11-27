import type { AgentToolResult, Theme, ToolRenderResultOptions } from '@earendil-works/pi-coding-agent';
import type * as BashViewModule from '@jackice/pi-ui/views/bash';
import type * as ThemeModule from '@jackice/pi-ui/core/theme';

import { adaptBash } from '../adapters/bash.js';
import { DEFAULT_CONFIG, type ToolUiConfig } from '../config.js';
import { loadPiUi } from '../integration/pi-ui-lazy.js';
import type { RendererLike, RendererPatch } from '../integration/resolver.js';
import { createPairCall, createPairResult, createPairState, resetPair, type PairState } from '../integration/slot-pair.js';

interface ResultContext {
  state: Record<PropertyKey, unknown>;
  args: unknown;
  toolCallId: string;
  durationMs?: number;
  cwd?: string;
  isError?: boolean;
}

const cacheKey = Symbol('pi-tool-ui-bash');
const pairKey = Symbol('pi-tool-ui-bash-pair');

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
  highlightCode: (code: string, language?: string) => readonly string[];
  Text: new (text: string, paddingX: number, paddingY: number) => { render(width: number): readonly string[]; invalidate?(): void };
}

export const defaultBashDeps: BashDeps = {
  highlightCode: () => [],
  Text: class { constructor(public text: string) {} render() { return [this.text]; } } as never,
};

export function createBashFactory(getConfig: () => ToolUiConfig = () => DEFAULT_CONFIG, deps: BashDeps = defaultBashDeps): (original: RendererLike) => RendererPatch {
  return (original) => ({
    ...(getConfig().tools.bash.layout === 'omp' ? {
      renderCall(args: unknown, _theme: Theme, context: { state: Record<PropertyKey, unknown> }) {
        const command = commandFrom(args);
        const text = new deps.Text(command.length === 0 ? 'bash' : `$ ${command}`, 0, 0);
        const pair = (context.state[pairKey] ??= createPairState()) as PairState;
        return createPairCall(pair, text);
      },
    } : {}),
    renderResult(result: AgentToolResult<unknown>, options: ToolRenderResultOptions, theme: Theme, context: ResultContext) {
      try {
        const bash = getConfig().tools.bash;
        const config = JSON.stringify(bash);
        const cached = context.state[cacheKey] as Cached | undefined;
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
        if (same) return cached.gate;
        const model = adaptBash({
          args: context.args,
          result: { content: result.content, details: result.details },
          options: { isPartial: options.isPartial, expanded: options.expanded },
          context: { isError: context.isError, durationMs: context.durationMs, cwd: context.cwd },
        });
        const { BashView } = loadPiUi<typeof BashViewModule>('@jackice/pi-ui/views/bash');
        const { fromPiTheme } = loadPiUi<typeof ThemeModule>('@jackice/pi-ui/core/theme');
        const viewConfig = {
          layout: bash.layout,
          commandRows: bash.command.previewRows,
          outputRows: bash.output.previewRows,
          ansi: bash.output.ansi,
          showTruncation: bash.output.showTruncation,
          showFullOutputPath: bash.output.showFullOutputPath,
          showDuration: bash.showDuration,
          showCwd: bash.showCwd,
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
        const fallback = () => new deps.Text(['$ ' + (commandFrom(context.args) || 'bash'), content].filter(Boolean).join('\n') || 'Bash result could not be rendered', 0, 0);
        const gate = createPairResult(pair, view, fallback);
        context.state[cacheKey] = {
          content: result.content, details: result.details, expanded: options.expanded,
          isPartial: options.isPartial, isError: context.isError === true, durationMs: context.durationMs,
          args: context.args, config, theme, view, gate,
        };
        return gate;
      } catch {
        // 适配或渲染失败时交还原生 renderer。
      }
      if (original.renderResult !== undefined) return original.renderResult(result, options, theme, context);
      return undefined;
    },
  } as RendererPatch);
}

function commandFrom(args: unknown): string {
  if (typeof args !== 'object' || args === null) return '';
  const command = (args as Record<string, unknown>).command;
  return typeof command === 'string' ? command : '';
}

export const bashFactory = createBashFactory();
