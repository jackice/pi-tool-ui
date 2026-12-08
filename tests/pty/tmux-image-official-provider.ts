/**
 * 官方 Pi 1.8.0 包的最小图片通道探针。
 *
 * 仅使用公开 `registerToolRenderer`、`ToolRenderContext` 与 pi-tui 导出；
 * 不写 stdout、不读宿主私有字段、不修改工具结果。用于验证：真实 read 图片块
 * 能通过 renderer 返回 DCS 上传、虚拟 placement、Unicode 占位符和定向删除。
 */

import { appendFileSync, readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from '@earendil-works/pi-ai';
import { getCapabilities, getCellDimensions, getImageDimensions, matchesKey } from '@earendil-works/pi-tui';

const PLACEHOLDER = '\u{10eeee}';
const CHUNK_SIZE = 4096;
const MAX_WIDTH_CELLS = 60;
const MAX_HEIGHT_CELLS = 20;
const DEFAULT_IMAGE_ID = 66051;
let requestInvalidate: (() => void) | undefined;

// Kitty Unicode 行列附加符号，仅收录探针所需的前 60 项。
const DIACRITICS = [
  0x305, 0x30d, 0x30e, 0x310, 0x312, 0x33d, 0x33e, 0x33f, 0x346, 0x34a, 0x34b, 0x34c, 0x350, 0x351, 0x352, 0x357,
  0x35b, 0x363, 0x364, 0x365, 0x366, 0x367, 0x368, 0x369, 0x36a, 0x36b, 0x36c, 0x36d, 0x36e, 0x36f, 0x483, 0x484,
  0x485, 0x486, 0x487, 0x592, 0x593, 0x594, 0x595, 0x597, 0x598, 0x599, 0x59c, 0x59d, 0x59e, 0x59f, 0x5a0, 0x5a1,
  0x5a8, 0x5a9, 0x5ab, 0x5ac, 0x5af, 0x5c4, 0x610, 0x611, 0x612, 0x613, 0x614, 0x615,
] as const;

interface ImageComponent {
  render(width: number): readonly string[];
  invalidate(): void;
}

interface ProbeState {
  imageId: number;
  uploaded: boolean;
  deleted: boolean;
  renders: number;
  delayFired?: boolean;
  delayDone?: boolean;
}

interface ProbeBlock {
  data: string;
  mimeType: string;
}

function wrapTmux(sequence: string): string {
  return `\x1bPtmux;${sequence.replaceAll('\x1b', '\x1b\x1b')}\x1b\\`;
}

function encodeUpload(data: string, imageId: number): string {
  const sequences: string[] = [];
  if (data.length <= CHUNK_SIZE) {
    sequences.push(`\x1b_Ga=t,f=100,q=2,i=${imageId};${data}\x1b\\`);
    return wrapTmux(sequences[0]!);
  }
  let offset = 0;
  let first = true;
  while (offset < data.length) {
    const chunk = data.slice(offset, offset + CHUNK_SIZE);
    const last = offset + CHUNK_SIZE >= data.length;
    if (first) sequences.push(`\x1b_Ga=t,f=100,q=2,i=${imageId},m=1;${chunk}\x1b\\`);
    else if (last) sequences.push(`\x1b_Gm=0,q=2;${chunk}\x1b\\`);
    else sequences.push(`\x1b_Gm=1,q=2;${chunk}\x1b\\`);
    first = false;
    offset += CHUNK_SIZE;
  }
  return sequences.map(wrapTmux).join('');
}

function encodeDelete(imageId: number): string {
  return wrapTmux(`\x1b_Ga=d,d=I,i=${imageId},q=2\x1b\\`);
}

function placeholderLine(imageId: number, row: number, columns: number): string {
  const foreground = `\x1b[38;2;${(imageId >> 16) & 0xff};${(imageId >> 8) & 0xff};${imageId & 0xff}m`;
  const rowDiacritic = String.fromCodePoint(DIACRITICS[row] ?? DIACRITICS[0]!);
  let line = foreground;
  for (let column = 0; column < columns; column++) {
    line += PLACEHOLDER + rowDiacritic + String.fromCodePoint(DIACRITICS[column] ?? DIACRITICS[0]!);
  }
  return line + '\x1b[39;59m';
}

function cellSize(
  widthPx: number,
  heightPx: number,
  maxColumns: number,
  maxRows: number,
  cell: { widthPx: number; heightPx: number },
): { columns: number; rows: number } {
  const widthScale = (maxColumns * cell.widthPx) / Math.max(1, widthPx);
  const heightScale = (maxRows * cell.heightPx) / Math.max(1, heightPx);
  const scale = Math.min(widthScale, heightScale);
  const columns = Math.max(1, Math.min(maxColumns, Math.ceil((widthPx * scale) / cell.widthPx)));
  const rows = Math.max(1, Math.min(maxRows, Math.ceil((heightPx * scale) / cell.heightPx)));
  return { columns, rows };
}

interface TmuxGeometry {
  cellWidthPx?: number;
  cellHeightPx?: number;
  clientFlags: string;
  windowActive: boolean;
  clients: number;
}

function readTmuxGeometry(): TmuxGeometry | undefined {
  const pane = process.env.TMUX_PANE;
  if (!pane) return undefined;
  try {
    const format = '#{client_cell_width}\t#{client_cell_height}\t#{client_flags}\t#{window_active}\t#{session_attached}';
    const output = execFileSync('tmux', ['display-message', '-p', '-t', pane, format], {
      encoding: 'utf8',
      timeout: 250,
      stdio: ['ignore', 'pipe', 'ignore'],
    }).trim();
    const [width, height, flags = '', active = '0', attached = '0'] = output.split('\t');
    const cellWidthPx = Number.parseInt(width ?? '', 10);
    const cellHeightPx = Number.parseInt(height ?? '', 10);
    const clients = Number.parseInt(attached, 10);
    return {
      cellWidthPx: Number.isFinite(cellWidthPx) && cellWidthPx > 0 ? cellWidthPx : undefined,
      cellHeightPx: Number.isFinite(cellHeightPx) && cellHeightPx > 0 ? cellHeightPx : undefined,
      clientFlags: flags,
      windowActive: active === '1',
      clients: Number.isFinite(clients) ? clients : 0,
    };
  } catch {
    return undefined;
  }
}

function createLog() {
  const path = process.env.PI_TMUX_IMAGE_PROBE_LOG;
  if (!path) throw new Error('PI_TMUX_IMAGE_PROBE_LOG is required');
  return (event: Record<string, unknown>): void => {
    appendFileSync(path, JSON.stringify(event) + '\n');
  };
}

function imageBlocks(result: { content: Array<{ type: string }> }): ProbeBlock[] {
  return result.content.filter((block): block is ProbeBlock & { type: 'image' } => block.type === 'image' && 'data' in block);
}

interface ContentBlock {
  type: string;
  text?: string;
  mimeType?: string;
  data?: string;
}

function isContentBlock(item: unknown): item is ContentBlock {
  if (item === null || typeof item !== 'object' || !('type' in item)) return false;
  const type = item.type;
  return typeof type === 'string' && (type === 'text' || type === 'image');
}

function contentSummaries(value: unknown): unknown[] {
  const found: unknown[] = [];
  const visit = (node: unknown): void => {
    if (Array.isArray(node)) {
      const blocks = node.filter(isContentBlock);
      if (blocks.some((block) => block.type === 'image')) {
        found.push(blocks.map((block) => block.type === 'image'
          ? { type: 'image', mimeType: block.mimeType, sha256: createHash('sha256').update(Buffer.from(block.data ?? '', 'base64')).digest('hex') }
          : { type: 'text', text: block.text }));
        return;
      }
      node.forEach(visit);
    } else if (node && typeof node === 'object') {
      Object.values(node).forEach(visit);
    }
  };
  visit(value);
  return found;
}

class ProbeImage implements ImageComponent {
  private readonly block: ProbeBlock;
  private readonly state: ProbeState;
  private readonly log: (event: Record<string, unknown>) => void;
  private uploadLine: string | undefined;
  private grid: string[] | undefined;
  private gridWidth = -1;

  constructor(block: ProbeBlock, state: ProbeState, log: (event: Record<string, unknown>) => void) {
    this.block = block;
    this.state = state;
    this.log = log;
  }

  invalidate(): void {
    this.grid = undefined;
  }

  render(width: number): readonly string[] {
    this.state.renders += 1;
    const delay = Number.parseInt(process.env.PI_IMAGE_DELAY_UPLOAD_MS ?? '0', 10);
    if (delay > 0 && !this.state.delayFired) {
      this.state.delayFired = true;
      setTimeout(() => {
        this.state.delayDone = true;
        requestInvalidate?.();
      }, delay);
    }
    if (delay > 0 && !this.state.delayDone) {
      return ['IMAGE_PROBE_WAIT'];
    }
    const available = Math.max(1, Math.min(MAX_WIDTH_CELLS, width));
    if (this.grid === undefined || this.gridWidth !== available) {
      const dimensions = getImageDimensions(this.block.data, this.block.mimeType);
      if (dimensions === null) {
        this.log({ event: 'image_dimensions_missing', mimeType: this.block.mimeType });
        return ['IMAGE_PROBE_UNREADABLE'];
      }
      const cell = getCellDimensions();
      const detected = readTmuxGeometry();
      const effectiveCell = detected?.cellWidthPx !== undefined && detected.cellHeightPx !== undefined
        ? { widthPx: detected.cellWidthPx, heightPx: detected.cellHeightPx }
        : cell;
      const size = cellSize(dimensions.widthPx, dimensions.heightPx, available, MAX_HEIGHT_CELLS, effectiveCell);
      const columns = size.columns;
      const rows = size.rows;
      this.uploadLine = encodeUpload(this.block.data, this.state.imageId);
      this.grid = [];
      for (let row = 0; row < rows; row++) this.grid.push(placeholderLine(this.state.imageId, row, columns));
      const placement = wrapTmux(`\x1b_Ga=p,U=1,q=2,i=${this.state.imageId},c=${columns},r=${rows}\x1b\\`);
      this.grid[0] = placement + this.grid[0];
      this.gridWidth = available;
      this.log({
        event: 'image_grid',
        width,
        available,
        columns,
        rows,
        imageId: this.state.imageId,
        base64Chars: this.block.data.length,
        uploadChars: this.uploadLine.length,
        cellSize: effectiveCell,
        tmuxGeometry: detected ?? null,
      });
    }
    if (!this.state.uploaded) {
      this.state.uploaded = true;
      this.state.deleted = false;
      return [this.uploadLine!, ...this.grid!];
    }
    return ['', ...this.grid!];
  }
}

class Cleanup implements ImageComponent {
  private sent = false;
  constructor(
    private readonly imageId: number,
    private readonly state: ProbeState,
    private readonly log: (event: Record<string, unknown>) => void,
  ) {}

  invalidate(): void {}

  render(): readonly string[] {
    if (!this.state.uploaded || this.state.deleted) return ['IMAGE_PROBE_COLLAPSED'];
    this.state.deleted = true;
    this.state.uploaded = false;
    this.log({ event: 'image_delete', imageId: this.imageId });
    return [encodeDelete(this.imageId), 'IMAGE_PROBE_COLLAPSED'];
  }
}

export default function (pi: ExtensionAPI): void {
  const log = createLog();
  const imagePath = process.env.PI_TMUX_IMAGE_PROBE_IMAGE ?? 'fixture.png';
  const imageId = Number.parseInt(process.env.PI_TMUX_IMAGE_PROBE_ID ?? String(DEFAULT_IMAGE_ID), 10);
  let latestInvalidate: (() => void) | undefined;
  const probeStates = new Set<ProbeState>();
  let capturedTui: import('@earendil-works/pi-tui').TUI | undefined;
  let shuttingDown = false;
  const exitPath = process.env.PI_IMAGE_EXIT_PATH;

  const orderProbe = process.env.PI_IMAGE_ORDER_PROBE === '1';
  const faux = fauxProvider({
    provider: 'tmux-image-official',
    models: [{ id: 'local', input: ['text', 'image'] }],
  });
  faux.setResponses(orderProbe
    ? [
        fauxAssistantMessage(fauxToolCall('read', { path: imagePath }, { id: 'official-read' }), { stopReason: 'toolUse' }),
        fauxAssistantMessage(fauxToolCall('image-order-probe', {}, { id: 'official-order' }), { stopReason: 'toolUse' }),
        fauxAssistantMessage('TMUX_IMAGE_OFFICIAL_DONE'),
      ]
    : [
        fauxAssistantMessage(fauxToolCall('read', { path: imagePath }, { id: 'official-read' }), { stopReason: 'toolUse' }),
        fauxAssistantMessage('TMUX_IMAGE_OFFICIAL_DONE'),
      ]);
  pi.registerProvider(faux.provider);

  pi.on('tool_call', (event) => {
    log({ event: 'tool_call', toolName: event.toolName });
  });

  pi.on('session_start', (event, ctx) => {
    shuttingDown = false;
    log({ event: 'session_start', mode: ctx.mode, reason: event.reason, sessionFile: ctx.sessionManager.getSessionFile() });
    if (exitPath === 'terminal-write' && ctx.mode === 'tui') {
      ctx.ui.setWidget('image-probe-capture', (tui) => {
        capturedTui = tui;
        log({ event: 'tui_captured' });
        return { render: () => [], invalidate() {} };
      });
    }
  });

  pi.on('session_shutdown', (event) => {
    shuttingDown = true;
    log({ event: 'session_shutdown', reason: event.reason, hasInvalidate: latestInvalidate !== undefined, hasTui: capturedTui !== undefined });
    if (exitPath === 'terminal-write' && capturedTui !== undefined) {
      try {
        for (const state of probeStates) {
          if (!state.uploaded || state.deleted) continue;
          capturedTui.terminal.write(encodeDelete(state.imageId));
          state.deleted = true;
          state.uploaded = false;
          log({ event: 'exit_terminal_write', reason: event.reason, imageId: state.imageId });
        }
      } catch (error) {
        log({ event: 'exit_terminal_write_error', reason: event.reason, message: String(error) });
      }
    }
    try {
      latestInvalidate?.();
      log({ event: 'session_shutdown_invalidate' });
    } catch (error) {
      log({ event: 'session_shutdown_invalidate_error', message: String(error) });
    }
  });

  pi.on('before_provider_request', (event) => {
    log({
      event: 'provider_request',
      payloadHash: createHash('sha256').update(JSON.stringify(event.payload)).digest('hex'),
      contentSequences: contentSummaries(event.payload),
    });
  });

  pi.registerTool({
    name: 'image-order-probe',
    label: 'Image order probe',
    description: 'Return one synthetic image block between text blocks.',
    parameters: { type: 'object', properties: {}, additionalProperties: false } as any,
    renderShell: 'self',
    renderCall: () => ({ render: () => ['ORDER_CALL'], invalidate() {} }),
    renderResult(result, options, _theme, context) {
      const blocks = imageBlocks(result);
      log({ event: 'order_render', partial: options.isPartial, expanded: options.expanded, kinds: result.content.map((block) => block.type), blocks: blocks.length,
        imageHashes: blocks.map((block) => createHash('sha256').update(Buffer.from(block.data, 'base64')).digest('hex')) });
      if (blocks.length === 0) return { render: () => ['ORDER_EMPTY'], invalidate() {} };
      const capabilities = getCapabilities();
      const state: ProbeState = (context.state.orderProbe ??= {
        imageId: imageId + 1,
        uploaded: false,
        deleted: false,
        renders: 0,
      } satisfies ProbeState);
      probeStates.add(state);
      if (options.isPartial || !options.expanded || !context.showImages || capabilities.images !== null) {
        if (state.uploaded && !state.deleted) return new Cleanup(state.imageId, state, log);
        return { render: () => ['ORDER_COLLAPSED'], invalidate() {} };
      }
      const image = new ProbeImage(blocks[0]!, state, log);
      return {
        render(width: number) {
          return ['ORDER_TEXT_BEFORE', ...image.render(width), 'ORDER_TEXT_AFTER'];
        },
        invalidate() { image.invalidate(); },
      };
    },
    async execute() {
      try {
        const data = readFileSync(imagePath).toString('base64');
        log({ event: 'order_execute', imagePath, chars: data.length });
        return {
          details: {},
          content: [
            { type: 'text', text: 'ORDER_TEXT_BEFORE' },
            { type: 'image', mimeType: 'image/png', data },
            { type: 'text', text: 'ORDER_TEXT_AFTER' },
          ],
        };
      } catch (error) {
        log({ event: 'order_execute_error', imagePath, message: String(error) });
        throw error;
      }
    },
  });

  pi.registerCommand('image-probe-switch', {
    description: 'Switch to another session file for lifecycle testing.',
    async handler(args, ctx) {
      const argument = args.trim();
      const target = argument === 'empty' ? (process.env.PI_IMAGE_SWITCH_TARGET ?? '') : argument;
      log({ event: 'switch_request', target });
      const result = await ctx.switchSession(target, {
        withSession: async (next) => {
          log({ event: 'switch_with_session', target });
          next.ui.notify('IMAGE_PROBE_SWITCHED');
        },
      });
      log({ event: 'switch_result', target, cancelled: result.cancelled });
    },
  });

  pi.registerCommand('image-probe-overlay', {
    description: 'Open a full-screen overlay to test placeholder compositing.',
    async handler(_args, ctx) {
      if (ctx.mode !== 'tui') return;
      log({ event: 'overlay_open' });
      await ctx.ui.custom<void>((tui, _theme, _keys, done) => ({
        render(width: number) {
          const rows = Math.max(1, tui.terminal.rows);
          return Array.from({ length: rows }, (_, row) => {
            const text = row === 0 ? 'IMAGE_PROBE_OVERLAY' : '';
            return `\x1b[48;2;40;40;80m${text.slice(0, width).padEnd(width)}\x1b[49m`;
          });
        },
        handleInput(data: string) {
          if (matchesKey(data, 'escape')) done();
        },
        invalidate() {},
      }), { overlay: true, overlayOptions: { col: 0, row: 0, width: '100%', maxHeight: '100%' } });
      log({ event: 'overlay_closed' });
    },
  });

  pi.registerToolRenderer((tool, next) => {
    const original = next();
    if (tool !== 'read' || !original?.renderResult) return original;
    const originalRenderResult = original.renderResult;
    return {
      ...original,
      renderResult(result, options, theme, context) {
        const blocks = imageBlocks(result);
        if (blocks.length === 0) return originalRenderResult(result, options, theme, context);
        const capabilities = getCapabilities();
        const geometry = readTmuxGeometry();
        const forceVisible = process.env.PI_TMUX_IMAGE_FORCE_VISIBLE === '1';
        const visible = forceVisible || geometry === undefined
          || (geometry.windowActive && geometry.clients === 1 && geometry.clientFlags.includes('attached'));
        latestInvalidate = context.invalidate;
        requestInvalidate = context.invalidate;
        const state: ProbeState = (context.state.officialImageProbe ??= {
          imageId,
          uploaded: false,
          deleted: false,
          renders: 0,
        } satisfies ProbeState);
        log({
          event: 'render_result',
          toolCallId: context.toolCallId,
          partial: options.isPartial,
          expanded: options.expanded,
          showImages: context.showImages,
          capabilities,
          cellSize: getCellDimensions(),
          kinds: result.content.map((block) => block.type),
          mimeTypes: blocks.map((block) => block.mimeType),
          imageHashes: blocks.map((block) => createHash('sha256').update(Buffer.from(block.data, 'base64')).digest('hex')),
          imageId: state.imageId,
          uploaded: state.uploaded,
          tmuxGeometry: geometry ?? null,
          visible,
        });
        probeStates.add(state);
        if (shuttingDown || !visible || options.isPartial || !options.expanded || !context.showImages || capabilities.images !== null) {
          if (state.uploaded && !state.deleted) return new Cleanup(state.imageId, state, log);
          return { render: () => ['IMAGE_PROBE_SUMMARY'], invalidate() {} };
        }
        return new ProbeImage(blocks[0]!, state, log);
      },
    };
  });
}
