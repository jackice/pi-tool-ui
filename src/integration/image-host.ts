import { execFile } from 'node:child_process';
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
  view(key: string, options: { maxWidthCells: number; maxHeightCells: number; cellSize?: { widthPx: number; heightPx: number } }): ImageViewLike;
  release(key: string): void;
  reset(): void;
  dispose(): void;
  setAttachment?(attachment: string): void;
}

export interface TerminalView {
  visible: boolean;
  pending?: boolean;
  supported?: boolean;
  attachment?: string;
  cellSize?: { widthPx: number; heightPx: number };
}

export interface TerminalProbe {
  check(onReady?: () => void): TerminalView;
  checkAsync?(): Promise<TerminalView>;
  peek?(): TerminalView | undefined;
  refreshCache?(): void;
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
  generation?: number;
  cellSize?: { widthPx: number; heightPx: number };
}

interface HostState {
  entries: Map<number, HostEntry>;
  cleanup?: string[];
}

export type TerminalImages = 'kitty' | 'iterm2' | 'auto' | false | undefined;

function nativeImageProtocol(setting: TerminalImages): boolean {
  const env = process.env['PI_IMAGE_PROTOCOL']?.toLowerCase();
  if (env !== undefined) return env === 'kitty' || env === 'iterm2' || env === 'none' || env === '0';
  return setting === 'kitty' || setting === 'iterm2' || setting === false;
}

function supportedOuterTerminal(): boolean {
  const program = (process.env['TERM_PROGRAM'] ?? '').toLowerCase();
  return /ghostty|kitty|wezterm|iterm/.test(program);
}

interface TextLike {
  new (text: string, paddingX: number, paddingY: number): PairRenderable;
}

export interface ImageContentDeps {
  Text: TextLike;
  loadBudget?: () => ImageBudgetLike | undefined;
  terminal?: TerminalProbe;
  terminalImages?: () => TerminalImages;
  terminalShowImages?: () => boolean | undefined;
}

function command(exe: string, args: string[]): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(exe, args, { encoding: 'utf8', timeout: 2000 }, (error, stdout) => {
      if (error) reject(error);
      else resolve(stdout.trim());
    });
  });
}

export function createDefaultTerminalProbe(): TerminalProbe {
  let cached: { at: number; value: TerminalView } | undefined;
  let pending: Promise<TerminalView> | undefined;
  let probeGeneration = 0;
  const listeners = new Set<() => void>();
  const forceVisible = (): TerminalView | undefined => {
    if (process.env['PI_TMUX_IMAGE_FORCE_VISIBLE'] !== '1') return undefined;
    const pane = process.env['TMUX_PANE'];
    return { visible: true, ...(pane ? { attachment: pane } : {}) };
  };
  const evaluate = async (): Promise<TerminalView> => {
    if (!process.env['TMUX']) return { visible: false, supported: false };
    const forced = forceVisible();
    if (forced !== undefined) return forced;
    if (!supportedOuterTerminal()) return { visible: false, supported: false };
    const passthrough = (await command('tmux', ['show-options', '-gv', 'allow-passthrough'])).toLowerCase();
    if (passthrough === 'off' || passthrough === '0') return { visible: false };
    const pane = process.env['TMUX_PANE'] ?? '';
    const [active = '0', paneActive = '0', attached = '0', zoomed = '0', sessionName = '', clientTerm = '', cellWidth = '0', cellHeight = '0'] = (await command('tmux', ['display-message', '-p', '-t', pane, '#{window_active}\t#{pane_active}\t#{session_attached}\t#{window_zoomed_flag}\t#{session_name}\t#{client_termname}\t#{client_cell_width}\t#{client_cell_height}'])).split('\t');
    if (clientTerm.startsWith('screen') || clientTerm.startsWith('tmux')) return { visible: false };
    if (active !== '1' || attached !== '1' || (zoomed === '1' && paneActive !== '1')) return { visible: false };
    let attachment = pane;
    try {
      const clients = (await command('tmux', ['list-clients', '-F', '#{client_tty}\t#{client_flags}\t#{client_session}'])).split('\n');
      const scoped = clients.filter((line) => sessionName === '' || line.split('\t')[2] === sessionName);
      const focused = scoped.find((line) => line.includes('focused')) ?? scoped[0];
      if (focused !== undefined) attachment = focused.split('\t')[0] ?? pane;
    } catch {
      // 没有可用 client 时使用 pane 作为稳定 attachment。
    }
    const widthPx = Number(cellWidth);
    const heightPx = Number(cellHeight);
    const cellSize = widthPx > 0 && heightPx > 0 ? { widthPx, heightPx } : undefined;
    return { visible: true, attachment: attachment || pane, ...(cellSize ? { cellSize } : {}) };
  };
  const start = (): Promise<TerminalView> => {
    if (pending !== undefined) return pending;
    const generation = ++probeGeneration;
    pending = evaluate()
      .catch((): TerminalView => ({ visible: false }))
      .then((value) => {
        if (generation !== probeGeneration) return value;
        cached = { at: Date.now(), value };
        pending = undefined;
        for (const listener of listeners) listener();
        listeners.clear();
        return value;
      });
    return pending;
  };
  return {
    check(onReady) {
      if (!process.env['TMUX']) return { visible: false, supported: false };
      const forced = forceVisible();
      if (forced !== undefined) return forced;
      if (!supportedOuterTerminal()) return { visible: false, supported: false };
      if (cached !== undefined && Date.now() - cached.at < 500) return cached.value;
      if (onReady !== undefined) listeners.add(onReady);
      void start();
      return { visible: false, pending: true };
    },
    async checkAsync() {
      if (!process.env['TMUX']) return { visible: false, supported: false };
      const forced = forceVisible();
      if (forced !== undefined) return forced;
      if (!supportedOuterTerminal()) return { visible: false, supported: false };
      if (cached !== undefined && Date.now() - cached.at < 500) return cached.value;
      return start();
    },
    peek() { return cached?.value; },
    refreshCache() {
      probeGeneration += 1;
      cached = undefined;
      pending = undefined;
    },
    invalidate() {
      probeGeneration += 1;
      cached = undefined;
      pending = undefined;
      listeners.clear();
    },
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
  cleanup(): string[];
  beginShutdown(): void;
  resume(): void;
  prime(): Promise<void>;
  setAttachment(attachment: string): boolean;
}

export function createImageHost(getConfig: () => ToolUiConfig, deps: ImageContentDeps): ImageHost {
  let budget: ImageBudgetLike | undefined;
  let failedLoad = false;
  const terminal = deps.terminal ?? createDefaultTerminalProbe();
  const states = new Set<HostState>();
  const invalidators = new Map<HostState, () => void>();
  let attachment: string | undefined;
  let pollTimer: ReturnType<typeof setInterval> | undefined;
  let pollGeneration = 0;
  let zoomTimer: ReturnType<typeof setTimeout> | undefined;
  let reattachTimer: ReturnType<typeof setTimeout> | undefined;
  let sawDetached = false;
  let reattaching = false;
  let shuttingDown = false;
  const budgetFor = (): ImageBudgetLike | undefined => {
    if (budget !== undefined || failedLoad) return budget;
    try {
      budget = (deps.loadBudget ?? lazyBudget)();
      if (budget === undefined) failedLoad = true;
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
        entry.generation = (entry.generation ?? 0) + 1;
      }
    }
    if (notify) for (const invalidate of [...invalidators.values()]) invalidate();
  };

  let lastCellSize: { widthPx: number; heightPx: number } | undefined;
  let attachmentResetQueued = false;
  const scheduleAttachmentReset = (next: string, previous: string | undefined): void => {
    if (previous === undefined || attachmentResetQueued) return;
    attachmentResetQueued = true;
    queueMicrotask(() => {
      attachmentResetQueued = false;
      if (attachment !== next || budget === undefined) return;
      try {
        budget.setAttachment?.(next);
      } catch {
        attachment = previous;
        return;
      }
      resetEntries(budget, false, false);
      for (const invalidate of [...invalidators.values()]) invalidate();
    });
  };
  const startEntry = (active: ImageBudgetLike, entry: HostEntry, block: { mimeType?: string; data?: string }, index: number, config: ToolUiConfig, context: HostContext, cellSize?: { widthPx: number; heightPx: number }): void => {
    if (entry.started) return;
    entry.started = true;
    entry.generation = (entry.generation ?? 0) + 1;
    entry.cellSize = cellSize;
    const generation = entry.generation;
    entry.key ??= `${context.toolCallId}:${index}`;
    const key = entry.key;
    const done = entry;
    active.prepare(key, { mimeType: block.mimeType!, data: block.data! }).then(() => {
      if (done.generation !== generation) return;
      try {
        done.view = active.view(key, { maxWidthCells: config.images.maxWidthCells, maxHeightCells: config.images.maxHeightCells, ...(cellSize ? { cellSize } : {}) });
        done.status = 'ready';
      } catch {
        done.status = 'failed';
      }
      context.invalidate?.();
    }).catch(() => {
      if (done.generation !== generation) return;
      done.status = 'failed';
      context.invalidate?.();
    });
  };

  const hostInternal = (result: HostResult, options: ImageHostOptions, _theme: Theme, context: HostContext): PairRenderable | undefined => {
    if (shuttingDown) return undefined;
    const config = getConfig();
    if (!config.enabled || !config.images.enabled || !config.tools.read.enabled || nativeImageProtocol(deps.terminalImages?.())) return undefined;
    const images = result.content.filter((block) => block.type === 'image' && block.data && block.mimeType);
    const state = (context.state['pi-tool-ui-image-host'] ??= { entries: new Map() }) as HostState;
    states.add(state);
    if (images.length === 0) {
      for (const [index, entry] of state.entries) {
        if (entry.view !== undefined) state.cleanup = [...(state.cleanup ?? []), ...entry.view.delete()];
        if (entry.key !== undefined) budget?.release(entry.key);
        state.entries.delete(index);
      }
      if ((state.cleanup?.length ?? 0) === 0) return undefined;
      return {
        render(width: number) {
          const lines = [...(state.cleanup ?? [])];
          state.cleanup = [];
          for (const block of result.content) {
            if (block.type === 'text' && block.text) lines.push(...new deps.Text(block.text, 0, 0).render(width));
          }
          return lines;
        },
        invalidate() {},
      };
    }
    if (!options.showImages || !options.expanded || options.isPartial) return undefined;
    if (context.invalidate !== undefined) invalidators.set(state, context.invalidate);
    const valid = images.slice(0, 4);
    const prepareImages = (view: TerminalView): void => {
      if (!view.visible) return;
      const active = budgetFor();
      if (active === undefined) return;
      lastCellSize = view.cellSize;
      if (view.attachment !== undefined && view.attachment !== attachment) {
        const previous = attachment;
        attachment = view.attachment;
        scheduleAttachmentReset(view.attachment, previous);
      }
      for (const [index, entry] of state.entries) {
        if (index >= images.length) {
          if (entry.view !== undefined) state.cleanup = [...(state.cleanup ?? []), ...entry.view.delete()];
          if (entry.key !== undefined) active.release(entry.key);
          state.entries.delete(index);
        }
      }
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
        startEntry(active, entry, block, index, config, context, lastCellSize);
      }
    };
    if (budgetFor() === undefined) return undefined;
    const view = terminal.check(() => { for (const invalidate of [...invalidators.values()]) invalidate(); });
    if (!view.visible && view.pending !== true) return undefined;
    if (view.visible) prepareImages(view);
    return {
      render(width: number) {
        if (shuttingDown) {
          return result.content.flatMap((block) => block.type === 'text' && block.text ? new deps.Text(block.text, 0, 0).render(width) : []);
        }
        const lines: string[] = [];
        if ((state.cleanup?.length ?? 0) > 0) {
          lines.push(...state.cleanup!);
          state.cleanup = [];
        }
        const probe = terminal.peek?.();
        const current = budgetFor();
        if (probe?.visible === true) prepareImages(probe);
        if (probe?.visible === false) {
          for (const block of result.content) {
            if (block.type === 'text' && block.text) lines.push(...new deps.Text(block.text, 0, 0).render(width));
            else if (block.type === 'image') lines.push('[image unavailable]');
          }
          return lines;
        }
        let imageIndex = 0;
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
            if (imageIndex > 4) {
              lines.push('[image omitted: limit 4]');
              continue;
            }
            if (entry?.status === 'pending' && !entry.started && current !== undefined) {
              startEntry(current, entry, block, index, getConfig(), context, lastCellSize);
            }
            if (entry?.status === 'ready' && entry.view) {
              if (lastCellSize !== undefined && JSON.stringify(entry.cellSize) !== JSON.stringify(lastCellSize) && entry.key !== undefined && current !== undefined) {
                try {
                  entry.view = current.view(entry.key, { maxWidthCells: getConfig().images.maxWidthCells, maxHeightCells: getConfig().images.maxHeightCells, cellSize: lastCellSize });
                  entry.cellSize = lastCellSize;
                } catch {
                  entry.status = 'failed';
                }
              }
              if (entry.status === 'ready' && entry.view) lines.push(...entry.view.render(width));
            } else if (entry?.status === 'failed') {
              lines.push('[image unavailable]');
            } else {
              lines.push('[preparing image]');
            }
          }
        }
        return lines;
      },
      invalidate() {
        for (const entry of state.entries.values()) entry.view?.invalidate();
      },
    };
  };
  const host = ((result: HostResult, options: ImageHostOptions, theme: Theme, context: HostContext): PairRenderable | undefined => hostInternal(result, options, theme, context)) as ImageHost;
  host.beginShutdown = () => { shuttingDown = true; };
  host.resume = () => { shuttingDown = false; };
  host.cleanup = () => {
    const lines: string[] = [];
    for (const state of states) {
      for (const entry of state.entries.values()) {
        if (entry.view !== undefined) {
          lines.push(...entry.view.delete());
          entry.view = undefined;
          entry.started = false;
        }
      }
      state.cleanup = [];
    }
    return lines;
  };
  host.reset = () => {
    pollGeneration += 1;
    if (pollTimer !== undefined) clearInterval(pollTimer); pollTimer = undefined;
    if (zoomTimer !== undefined) clearTimeout(zoomTimer); zoomTimer = undefined;
    if (reattachTimer !== undefined) clearTimeout(reattachTimer); reattachTimer = undefined;
    sawDetached = false;
    reattaching = false;
    if (budget !== undefined) resetEntries(budget, false, false);
    budget?.reset();
    budget = undefined;
    failedLoad = false;
    attachment = undefined;
    states.clear();
    invalidators.clear();
    terminal.invalidate();
  };
  host.prime = async () => {
    if (shuttingDown) return;
    const config = getConfig();
    if (!config.enabled || !config.images.enabled || !config.tools.read.enabled || nativeImageProtocol(deps.terminalImages?.())) return;
    if (deps.terminalShowImages?.() === false) return;
    if (!process.env['TMUX']) return;
    if (terminal.checkAsync !== undefined) await terminal.checkAsync();
    else terminal.check();
    if (pollTimer === undefined) {
      const generation = ++pollGeneration;
      pollTimer = setInterval(async () => {
        if (generation !== pollGeneration || shuttingDown) return;
        terminal.refreshCache?.() ?? terminal.invalidate();
        const current = terminal.checkAsync !== undefined ? await terminal.checkAsync() : terminal.check();
        if (generation !== pollGeneration || shuttingDown) return;
        if (current.visible !== true) { sawDetached = true; return; }
        if (!sawDetached || reattaching) return;
        sawDetached = false;
        reattaching = true;
        const pane = process.env['TMUX_PANE'];
        if (pane) {
          execFile('tmux', ['resize-pane', '-Z', '-t', pane], () => {
            zoomTimer = setTimeout(() => {
              zoomTimer = undefined;
              execFile('tmux', ['resize-pane', '-Z', '-t', pane], () => {});
            }, 150);
          });
        }
        host.refresh();
        reattachTimer = setTimeout(() => { reattachTimer = undefined; reattaching = false; }, 800);
      }, 1000);
      pollTimer.unref?.();
    }
  };
  host.refresh = () => {
    terminal.invalidate();
    if (budget !== undefined) {
      resetEntries(budget, true, false);
      budget.dispose();
    }
    failedLoad = false;
    budget = undefined;
    for (const invalidate of [...invalidators.values()]) invalidate();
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
