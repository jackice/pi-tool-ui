import { execFileSync } from 'node:child_process';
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
  setAttachment?(attachment: string): void;
}

export interface TerminalView {
  visible: boolean;
  attachment?: string;
}

export interface TerminalProbe {
  check(): TerminalView;
  invalidate(): void;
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
  terminal?: TerminalProbe;
}

function command(exe: string, args: string[]): string {
  return execFileSync(exe, args, { encoding: 'utf8', timeout: 2000 }).trim();
}

export function createDefaultTerminalProbe(): TerminalProbe {
  let cached: { at: number; value: TerminalView } | undefined;
  return {
    check() {
      if (!process.env['TMUX']) return { visible: true };
      if (cached !== undefined && Date.now() - cached.at < 500) return cached.value;
      let value: TerminalView;
      try {
        if (process.env['PI_TMUX_IMAGE_FORCE_VISIBLE'] === '1') {
          value = { visible: true, attachment: process.env['TMUX_PANE'] ?? 'tmux' };
        } else {
          const passthrough = command('tmux', ['show-options', '-gv', 'allow-passthrough']).toLowerCase();
          if (passthrough === 'off' || passthrough === '0') value = { visible: false };
          else {
            const pane = process.env['TMUX_PANE'] ?? '';
            const [active = '0', paneActive = '0', attached = '0', sessionName = ''] = command('tmux', ['display-message', '-p', '-t', pane, '#{window_active}\t#{pane_active}\t#{session_attached}\t#{session_name}']).split('\t');
            if (active !== '1' || paneActive !== '1' || attached === '0') value = { visible: false };
            else {
              let attachment = pane;
              try {
                const clients = command('tmux', ['list-clients', '-F', '#{client_tty}\t#{client_flags}\t#{client_session}']).split('\n');
                const scoped = clients.filter((line) => sessionName === '' || line.split('\t')[2] === sessionName);
                const focused = scoped.find((line) => line.includes('focused')) ?? scoped[0];
                if (focused !== undefined) attachment = focused.split('\t')[0] ?? pane;
              } catch {
                // 没有可用 client 时使用 pane 作为稳定 attachment。
              }
              value = { visible: true, attachment: attachment || pane };
            }
          }
        }
      } catch {
        value = { visible: false };
      }
      cached = { at: Date.now(), value };
      return value;
    },
    invalidate() { cached = undefined; },
  };
}

function lazyBudget(): ImageBudgetLike | undefined {
  try {
    return loadPiUi<{ createImageBudget: () => ImageBudgetLike }>('@jackice/pi-ui/image').createImageBudget();
  } catch {
    return undefined;
  }
}

type HostContext = { state: Record<PropertyKey, unknown>; toolCallId: string; invalidate?: () => void };
type HostResult = { content: Array<{ type: string; text?: string; mimeType?: string; data?: string }> };

export interface ImageHost {
  (result: HostResult, options: ImageHostOptions, theme: Theme, context: HostContext): PairRenderable | undefined;
  reset(): void;
  refresh(): void;
  setAttachment(attachment: string): boolean;
}

export function createImageHost(getConfig: () => ToolUiConfig, deps: ImageContentDeps): ImageHost {
  let budget: ImageBudgetLike | undefined;
  let failedLoad = false;
  const terminal = deps.terminal ?? createDefaultTerminalProbe();
  const states = new Set<HostState>();
  const invalidators = new Set<() => void>();
  let attachment: string | undefined;
  const budgetFor = (): ImageBudgetLike | undefined => {
    if (budget !== undefined || failedLoad) return budget;
    try {
      budget = (deps.loadBudget ?? lazyBudget)();
    } catch {
      failedLoad = true;
    }
    return budget;
  };

  const resetEntries = (active: ImageBudgetLike, deleteViews: boolean, notify = true): void => {
    for (const state of states) {
      for (const entry of state.entries.values()) {
        if (deleteViews && entry.view !== undefined) {
          const deleted = entry.view.delete();
          if (deleted.length > 0) entry.deleteLines = [...(entry.deleteLines ?? []), ...deleted];
        }
        if (entry.key !== undefined) active.release(entry.key);
        entry.view = undefined;
        entry.status = 'pending';
        entry.started = false;
      }
    }
    if (notify) for (const invalidate of invalidators) invalidate();
  };

  const startEntry = (active: ImageBudgetLike, entry: HostEntry, block: { mimeType?: string; data?: string }, index: number, config: ToolUiConfig, context: HostContext): void => {
    if (entry.started) return;
    entry.started = true;
    entry.key ??= `${context.toolCallId}:${index}`;
    const key = entry.key;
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
  };

  const host = ((result: HostResult, options: ImageHostOptions, _theme: Theme, context: HostContext): PairRenderable | undefined => {
    const config = getConfig();
    if (!config.enabled || !config.images.enabled || !config.tools.read.enabled || nativeImageProtocol()) return undefined;
    if (!options.showImages || !options.expanded || options.isPartial) return undefined;
    const view = terminal.check();
    if (!view.visible) return undefined;
    const images = result.content.filter((block) => block.type === 'image' && block.data && block.mimeType);
    if (images.length === 0) return undefined;
    const valid = images.slice(0, 4);
    const active = budgetFor();
    if (active === undefined) return undefined;
    if (view.attachment !== undefined && view.attachment !== attachment) {
      if (active.setAttachment !== undefined) {
        try {
          active.setAttachment(view.attachment);
        } catch {
          return undefined;
        }
      }
      attachment = view.attachment;
      resetEntries(active, false);
    }
    const state = (context.state['pi-tool-ui-image-host'] ??= { entries: new Map() }) as HostState;
    states.add(state);
    if (context.invalidate !== undefined) invalidators.add(context.invalidate);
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
      startEntry(active, entry, block, index, config, context);
    }
    return {
      render(width: number) {
        const lines: string[] = [];
        let imageIndex = 0;
        const current = budgetFor();
        for (const block of result.content) {
          if (block.type === 'text' && block.text) {
            lines.push(...new deps.Text(block.text, 0, 0).render(width));
          } else if (block.type === 'image') {
            const index = imageIndex++;
            const entry = state.entries.get(index);
            if (entry?.deleteLines) {
              lines.push(...entry.deleteLines);
              entry.deleteLines = [];
            }
            if (entry?.status === 'pending' && !entry.started && current !== undefined) {
              startEntry(current, entry, block, index, getConfig(), context);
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
    attachment = undefined;
    states.clear();
    invalidators.clear();
    terminal.invalidate();
  };
  host.refresh = () => {
    terminal.invalidate();
    if (budget !== undefined) {
      resetEntries(budget, true, false);
      budget.dispose();
    }
    failedLoad = false;
    budget = undefined;
    for (const invalidate of invalidators) invalidate();
  };
  host.setAttachment = (next) => {
    if (next === attachment) return true;
    const active = budgetFor();
    if (active?.setAttachment === undefined) return false;
    try {
      active.setAttachment(next);
    } catch {
      return false;
    }
    attachment = next;
    resetEntries(active, false);
    return true;
  };
  return host;
}
