import type { Theme } from '@earendil-works/pi-coding-agent';
import type { ToolUiConfig } from '../config.js';
import { loadPiUi } from './pi-ui-lazy.js';
import type { PairRenderable } from './slot-pair.js';

export interface ImageViewLike {
  render(width: number): readonly string[];
  invalidate(): void;
  delete(): readonly string[];
  readonly submitted: boolean;
}

export interface ImageBudgetLike {
  prepare(key: string, input: { mimeType: string; data: string }): Promise<void>;
  view(key: string, options: { maxWidthCells: number; maxHeightCells: number }): ImageViewLike;
  release(key: string): void;
  reset(): void;
  dispose(): void;
}

interface ImageHostOptions {
  showImages?: boolean;
  expanded?: boolean;
  isPartial?: boolean;
  invalidate?: () => void;
}

interface HostEntry {
  status: 'pending' | 'ready' | 'failed';
  view?: ImageViewLike;
  data?: string;
  key?: string;
  deleteLines?: readonly string[];
  started?: boolean;
}

interface HostState {
  entries: Map<number, HostEntry>;
}

function nativeImageProtocol(): boolean {
  const protocol = process.env['PI_IMAGE_PROTOCOL']?.toLowerCase();
  return protocol === 'kitty' || protocol === 'iterm2' || protocol === 'none' || protocol === '0';
}

interface TextLike {
  new (text: string, paddingX: number, paddingY: number): PairRenderable;
}

export interface ImageContentDeps {
  Text: TextLike;
  loadBudget?: () => ImageBudgetLike | undefined;
}

function lazyBudget(): ImageBudgetLike | undefined {
  try {
    return loadPiUi<{ createImageBudget: () => ImageBudgetLike }>('@jackice/pi-ui/image').createImageBudget();
  } catch {
    return undefined;
  }
}

export interface ImageHost {
  (result: { content: Array<{ type: string; text?: string; mimeType?: string; data?: string }> }, options: ImageHostOptions, theme: Theme, context: { state: Record<PropertyKey, unknown>; toolCallId: string; invalidate?: () => void }): PairRenderable | undefined;
  reset(): void;
}

export function createImageHost(getConfig: () => ToolUiConfig, deps: ImageContentDeps): ImageHost {
  let budget: ImageBudgetLike | undefined;
  let failedLoad = false;
  const budgetFor = (): ImageBudgetLike | undefined => {
    if (budget !== undefined || failedLoad) return budget;
    try {
      budget = (deps.loadBudget ?? lazyBudget)();
    } catch {
      failedLoad = true;
    }
    return budget;
  };

  const host = ((result: { content: Array<{ type: string; text?: string; mimeType?: string; data?: string }> }, options: ImageHostOptions, _theme: Theme, context: { state: Record<PropertyKey, unknown>; toolCallId: string; invalidate?: () => void }): PairRenderable | undefined => {
    const config = getConfig();
    if (!config.enabled || !config.images.enabled || !config.tools.read.enabled || nativeImageProtocol()) return undefined;
    if (!options.showImages || !options.expanded || options.isPartial) return undefined;
    const images = result.content.filter((block) => block.type === 'image' && block.data && block.mimeType);
    if (images.length === 0) return undefined;
    const valid = images.slice(0, 4);
    const active = budgetFor();
    if (active === undefined) return undefined;
    const state = (context.state['pi-tool-ui-image-host'] ??= { entries: new Map() }) as HostState;
    for (const [index, block] of valid.entries()) {
      let entry = state.entries.get(index);
      if (entry !== undefined && entry.data !== block.data) {
        const deleted = entry.view?.delete() ?? [];
        if (entry.key !== undefined) active.release(entry.key);
        entry = { status: 'pending', data: block.data, key: entry.key, deleteLines: deleted };
        state.entries.set(index, entry);
      }
      if (entry === undefined) {
        entry = { status: 'pending', data: block.data, key: `${context.toolCallId}:${index}` };
        state.entries.set(index, entry);
      }
      if (!entry.started) {
        entry.started = true;
        const key = entry.key!;
        const done = entry;
        active.prepare(key, { mimeType: block.mimeType!, data: block.data! }).then(() => {
          try {
            done.view = active.view(key, { maxWidthCells: config.images.maxWidthCells, maxHeightCells: config.images.maxHeightCells });
            done.status = 'ready';
          } catch {
            done.status = 'failed';
          }
          context.invalidate?.();
        }).catch(() => {
          done.status = 'failed';
          context.invalidate?.();
        });
      }
    }
    return {
      render(width: number) {
        const lines: string[] = [];
        let imageIndex = 0;
        for (const block of result.content) {
          if (block.type === 'text' && block.text) {
            lines.push(...new deps.Text(block.text, 0, 0).render(width));
          } else if (block.type === 'image') {
            const entry = state.entries.get(imageIndex++);
            if (entry?.deleteLines) {
              lines.push(...entry.deleteLines);
              entry.deleteLines = [];
            }
            if (entry?.status === 'ready' && entry.view) lines.push(...entry.view.render(width));
            else if (entry?.status === 'failed') lines.push(`[image unavailable]`);
            else lines.push(`[preparing image]`);
          }
        }
        return lines;
      },
      invalidate() {
        for (const entry of state.entries.values()) entry.view?.invalidate();
      },
    };
  }) as ImageHost;
  host.reset = () => {
    budget?.reset();
    budget = undefined;
    failedLoad = false;
  };
  return host;
}
