import { execFile } from 'node:child_process';
import { convertToPng } from '@earendil-works/pi-coding-agent';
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

interface StateRegistration {
  invalidate?: () => void;
}

export type TerminalImages = 'kitty' | 'iterm2' | 'auto' | false | undefined;

function nativeImageProtocol(setting: TerminalImages): boolean {
  const env = process.env['PI_IMAGE_PROTOCOL']?.toLowerCase();
  if (env !== undefined) return env === 'kitty' || env === 'iterm2' || env === 'none' || env === '0';
  return setting === 'kitty' || setting === 'iterm2' || setting === false;
}

function supportedOuterTerminal(program = process.env['TERM_PROGRAM'] ?? ''): boolean {
  return /ghostty|kitty|wezterm|iterm/i.test(program);
}

async function outerTerminalSupported(): Promise<boolean> {
  if (supportedOuterTerminal()) return true;
  if ((process.env['TERM_PROGRAM'] ?? '').toLowerCase() !== 'tmux') return false;
  try {
    const raw = await command('tmux', ['show-environment', '-g', 'TERM_PROGRAM']);
    const value = raw.includes('=') ? raw.slice(raw.indexOf('=') + 1) : raw;
    return supportedOuterTerminal(value);
  } catch {
    return false;
  }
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
    if (!(await outerTerminalSupported())) return { visible: false, supported: false };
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
      if ((process.env['TERM_PROGRAM'] ?? '').toLowerCase() !== 'tmux' && !supportedOuterTerminal()) return { visible: false, supported: false };
      if (cached !== undefined && Date.now() - cached.at < 500) return cached.value;
      if (onReady !== undefined) listeners.add(onReady);
      void start();
      return { visible: false, pending: true };
    },
    async checkAsync() {
      if (!process.env['TMUX']) return { visible: false, supported: false };
      const forced = forceVisible();
      if (forced !== undefined) return forced;
      if ((process.env['TERM_PROGRAM'] ?? '').toLowerCase() !== 'tmux' && !supportedOuterTerminal()) return { visible: false, supported: false };
      if (cached !== undefined && Date.now() - cached.at < 500) return cached.value;
      return start();
    },
    peek() { return cached?.value; },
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
  const registry = new Map<HostState, StateRegistration>();
  const pendingCleanup: string[] = [];
  // 与 ImageBudget 默认 maxActive=8 对齐，避免失活状态占满预算槽位。
  const MAX_RETAINED_ENTRIES = 8;
  const MAX_RETAINED_STATES = 8;
  let attachment: string | undefined;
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

  const invalidateAll = (): void => {
    for (const registration of Array.from(registry.values())) registration.invalidate?.();
  };

  const touchState = (state: HostState, invalidate?: () => void): void => {
    const existing = registry.get(state);
    if (existing !== undefined) {
      if (invalidate !== undefined) existing.invalidate = invalidate;
      registry.delete(state);
      registry.set(state, existing);
      return;
    }
    registry.set(state, invalidate === undefined ? {} : { invalidate });
  };

  const touchRegistered = (state: HostState): void => {
    const existing = registry.get(state);
    if (existing === undefined) return;
    registry.delete(state);
    registry.set(state, existing);
  };

  const retireEntry = (entry: HostEntry, active: ImageBudgetLike | undefined): string[] => {
    entry.generation = (entry.generation ?? 0) + 1;
    const lines = [...(entry.deleteLines ?? []), ...(entry.view?.delete() ?? [])];
    entry.deleteLines = undefined;
    entry.view = undefined;
    if (entry.key !== undefined && active !== undefined) active.release(entry.key);
    return lines;
  };

  const retireState = (state: HostState, active: ImageBudgetLike | undefined): void => {
    pendingCleanup.push(...(state.cleanup ?? []));
    state.cleanup = undefined;
    for (const entry of state.entries.values()) pendingCleanup.push(...retireEntry(entry, active));
    state.entries.clear();
    registry.delete(state);
  };

  const retainedEntryCount = (): number => {
    let count = 0;
    for (const state of registry.keys()) count += state.entries.size;
    return count;
  };

  const trimRegistry = (keep: HostState, active: ImageBudgetLike | undefined): void => {
    while (registry.size > MAX_RETAINED_STATES || retainedEntryCount() > MAX_RETAINED_ENTRIES) {
      const oldest = registry.keys().next().value;
      if (oldest === undefined || oldest === keep) break;
      retireState(oldest, active);
    }
  };

  const resetEntries = (active: ImageBudgetLike, deleteViews: boolean, notify = true): void => {
    for (const state of registry.keys()) {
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
    if (notify) invalidateAll();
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
      invalidateAll();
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
    void (async () => {
      let mimeType = block.mimeType!;
      let data = block.data!;
      if (mimeType !== 'image/png') {
        const converted = await convertToPng(data, mimeType);
        if (converted === null) throw new Error('image conversion failed');
        mimeType = converted.mimeType;
        data = converted.data;
      }
      if (done.generation !== generation) return;
      await active.prepare(key, { mimeType, data });
      if (done.generation !== generation) return;
      done.view = active.view(key, { maxWidthCells: config.images.maxWidthCells, maxHeightCells: config.images.maxHeightCells, ...(cellSize ? { cellSize } : {}) });
      done.status = 'ready';
      context.invalidate?.();
    })().catch(() => {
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
    if (images.length === 0) {
      const cleanup = [...(state.cleanup ?? [])];
      state.cleanup = undefined;
      for (const [index, entry] of state.entries) {
        cleanup.push(...retireEntry(entry, budget));
        state.entries.delete(index);
      }
      registry.delete(state);
      if (cleanup.length === 0) return undefined;
      pendingCleanup.push(...cleanup);
      return {
        render(width: number) {
          const lines: string[] = [];
          if (pendingCleanup.length > 0) lines.push(...pendingCleanup.splice(0));
          for (const block of result.content) {
            if (block.type === 'text' && block.text) lines.push(...new deps.Text(block.text, 0, 0).render(width));
          }
          return lines;
        },
        invalidate() {},
      };
    }
    if (!options.showImages || !options.expanded || options.isPartial) return undefined;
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
      touchState(state, context.invalidate);
      for (const [index, entry] of state.entries) {
        if (index >= images.length) {
          const lines = retireEntry(entry, active);
          if (lines.length > 0) state.cleanup = [...(state.cleanup ?? []), ...lines];
          state.entries.delete(index);
        }
      }
      for (const [index, block] of valid.entries()) {
        let entry = state.entries.get(index);
        if (entry !== undefined && entry.data !== block.data) {
          const lines = retireEntry(entry, active);
          entry = { status: 'pending', data: block.data, key: entry.key, ...(lines.length === 0 ? {} : { deleteLines: lines }) };
          state.entries.set(index, entry);
        }
        if (entry === undefined) {
          entry = { status: 'pending', data: block.data, key: `${context.toolCallId}:${index}` };
          state.entries.set(index, entry);
        }
      }
      trimRegistry(state, active);
      for (const [index, block] of valid.entries()) {
        const entry = state.entries.get(index);
        if (entry !== undefined) startEntry(active, entry, block, index, config, context, lastCellSize);
      }
    };
    if (budgetFor() === undefined) return undefined;
    const view = terminal.check(() => invalidateAll());
    if (!view.visible && view.pending !== true) return undefined;
    touchState(state, context.invalidate);
    if (view.visible) prepareImages(view);
    else trimRegistry(state, budget);
    return {
      render(width: number) {
        if (shuttingDown) {
          return result.content.flatMap((block) => block.type === 'text' && block.text ? new deps.Text(block.text, 0, 0).render(width) : []);
        }
        touchRegistered(state);
        const lines: string[] = [];
        if (pendingCleanup.length > 0) lines.push(...pendingCleanup.splice(0));
        if ((state.cleanup?.length ?? 0) > 0) {
          lines.push(...state.cleanup!);
          state.cleanup = [];
        }
        const probe = terminal.peek?.();
        const current = budgetFor();
        if (probe?.visible === true && registry.has(state)) prepareImages(probe);
        if (pendingCleanup.length > 0) lines.push(...pendingCleanup.splice(0));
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
            } else if (entry?.status === 'failed' || !registry.has(state)) {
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
    lines.push(...pendingCleanup.splice(0));
    for (const state of registry.keys()) {
      if (state.cleanup !== undefined) {
        lines.push(...state.cleanup);
        state.cleanup = [];
      }
      for (const entry of state.entries.values()) {
        if (entry.deleteLines !== undefined) {
          lines.push(...entry.deleteLines);
          entry.deleteLines = undefined;
        }
        if (entry.view !== undefined) {
          lines.push(...entry.view.delete());
          entry.view = undefined;
          entry.started = false;
        }
      }
    }
    return lines;
  };
  host.reset = () => {
    if (budget !== undefined) resetEntries(budget, false, false);
    budget?.reset();
    budget = undefined;
    failedLoad = false;
    attachment = undefined;
    registry.clear();
    pendingCleanup.length = 0;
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
  };
  host.refresh = () => {
    terminal.invalidate();
    if (budget !== undefined) {
      resetEntries(budget, true, false);
      budget.dispose();
    }
    failedLoad = false;
    budget = undefined;
    invalidateAll();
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
