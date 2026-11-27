import type { AgentToolResult, Theme, ToolRenderResultOptions } from '@earendil-works/pi-coding-agent';
import type * as DiffModule from '@jackice/pi-ui/diff';
import type * as ThemeModule from '@jackice/pi-ui/core/theme';
import type * as EditViewModule from '@jackice/pi-ui/views/edit';

import { adaptNativeEdit } from '../adapters/native-edit.js';
import { DEFAULT_CONFIG, type ToolUiConfig } from '../config.js';
import { loadPiUi } from '../integration/pi-ui-lazy.js';
import type { RendererLike, RendererPatch } from '../integration/resolver.js';
import { createPairCall, createPairResult, createPairState, resetPair, type PairRenderable, type PairState } from '../integration/slot-pair.js';

const cacheKey = Symbol('pi-tool-ui-diff');
const pairKey = Symbol('pi-tool-ui-diff-pair');

interface CachedDiff {
  details: unknown;
  durationMs: number | undefined;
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
}

export type DiffFactory = (original: RendererLike) => RendererPatch;

export interface DiffDeps { Text: new (text: string, paddingX: number, paddingY: number) => { render(width: number): string[] } }

export function createDiffFactory(mode: 'edit' | 'hashline', deps: DiffDeps = { Text: class { constructor(public text: string) {} render() { return [this.text]; } } as never }, getConfig: () => ToolUiConfig = () => DEFAULT_CONFIG): DiffFactory {
  const native = mode === 'edit';
  return (original) => ({
    ...(native ? {} : { renderShell: 'self' as const }),
    renderCall(args: unknown, theme: Theme, context: { state: Record<PropertyKey, unknown> }) {
      const layout = getConfig().tools[mode].layout;
      if (layout !== 'omp') return original.renderCall?.(args, theme, context);
      const record = typeof args === 'object' && args !== null ? args as Record<string, unknown> : {};
      const path = typeof record.path === 'string' ? record.path : mode;
      const text = new deps.Text(`${mode} ${path}`, 0, 0);
      const pair = (context.state[pairKey] ??= createPairState()) as PairState;
      return createPairCall(pair, text);
    },
    renderResult(result: AgentToolResult<unknown>, options: ToolRenderResultOptions, theme: Theme, context: ResultContext) {
      try {
      if (!options.isPartial && (!native || !context.isError)) {
        const cached = context.state[cacheKey] as CachedDiff | undefined;
        const { durationMs, toolCallId } = context;
        const sameResult = cached !== undefined && cached.details === result.details && cached.durationMs === durationMs;
        if (sameResult && cached.theme === theme && cached.expanded === options.expanded) return cached.gate;
        const timing = { toolCallId, ...(durationMs === undefined ? {} : { durationMs }) };
        const model = sameResult ? cached.model : native
          ? adaptNativeEdit(result.details, context.args, timing)
          : loadPiUi<typeof DiffModule>('@jackice/pi-ui/diff').adaptHashlineDetails(result.details, timing);
        if (model !== undefined) {
          const { EditView } = loadPiUi<typeof EditViewModule>('@jackice/pi-ui/views/edit');
          const { fromPiTheme } = loadPiUi<typeof ThemeModule>('@jackice/pi-ui/core/theme');
          const viewConfig = { layout: getConfig().tools[mode].layout };
          const view = new EditView(fromPiTheme(theme), { model, expanded: options.expanded, ...viewConfig });
          const pair = (context.state[pairKey] ??= createPairState()) as PairState;
          resetPair(pair, view);
          const content = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n').slice(0, 10_000);
          const fallback = new deps.Text(content.length === 0 ? `${mode} result could not be rendered` : content, 0, 0);
          const gate = createPairResult(pair, view, fallback);
          context.state[cacheKey] = { details: result.details, durationMs, theme, expanded: options.expanded, model, view, gate };
          return gate;
        }
      }
      } catch {
        // 下游 renderer 是安全回退；异常不能冒泡到宿主。
      }
      if (original.renderResult !== undefined) return original.renderResult(result, options, theme, context);
      const text = result.content.flatMap((block) => block.type === 'text' ? [block.text] : []).join('\n');
      return new deps.Text(theme.fg('toolOutput', text), 0, 0);
    },
  } as RendererPatch);
}

export const editFactory = createDiffFactory('edit');
export const hashlineFactory = createDiffFactory('hashline');
