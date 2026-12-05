import type { ToolName, ToolUiConfig } from '../config.js';
import { resolveShellPlan, type Shell, type ShellPlan } from './card-host.js';

export interface RendererLike {
  renderShell?: Shell;
  renderCall?: (...args: unknown[]) => unknown;
  renderResult?: (...args: unknown[]) => unknown;
  [key: string]: unknown;
}

export type RendererPatch = Partial<RendererLike>;
export type RendererFactory = (original: RendererLike, plan: ShellPlan) => RendererPatch;
export type ToolRendererResolver = <T extends RendererLike | undefined>(name: string, next: () => T) => T;

const allowed: Partial<Record<ToolName, readonly (keyof RendererLike)[]>> = {
  edit: ['renderShell', 'renderCall', 'renderResult'],
  hashline: ['renderShell', 'renderCall', 'renderResult'],
  bash: ['renderShell', 'renderCall', 'renderResult'],
  write: ['renderShell', 'renderCall', 'renderResult'],
  read: ['renderShell', 'renderCall', 'renderResult'],
};

export function createResolver(getConfig: () => ToolUiConfig, factories: Partial<Record<ToolName, RendererFactory>>): ToolRendererResolver {
  return (name, next) => {
    const original = next();
    if (original === undefined) return original;
    const config = getConfig();
    if (!config.enabled || !(name in factories)) return original;
    const tool = name as ToolName;
    if (!config.tools[tool].enabled) return original;
    const plan = resolveShellPlan(tool, config.tools[tool].layout, original.renderShell);
    const patch = factories[tool]!(original, plan);
    const merged = { ...original } as RendererLike;
    for (const field of allowed[tool] ?? []) {
      if (field === 'renderShell' && (plan.omp || tool !== 'hashline')) continue;
      if (field in patch) merged[field] = patch[field];
    }
    if (plan.omp) merged.renderShell = plan.effective;
    return merged as typeof original;
  };
}
