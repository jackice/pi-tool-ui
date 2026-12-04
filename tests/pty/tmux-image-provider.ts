import { appendFileSync, readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from '@earendil-works/pi-ai';
import { Container, matchesKey, Spacer, Text, visibleWidth } from '@earendil-works/pi-tui';

const placeholder = '\x1b[38;2;1;2;3m\u{10eeee}\u0305\u0305\x1b[39m';
const placement = '\x1b_Ga=p,U=1,q=2,i=66051,c=1,r=1;\x1b\\';
const wrappedPlacement = '\x1bPtmux;' + placement.replaceAll('\x1b', '\x1b\x1b') + '\x1b\\';

function contentSequences(value: unknown): Array<Array<{ type: string; text?: string; mimeType?: string; imageHash?: string }>> {
  const found: Array<Array<{ type: string; text?: string; mimeType?: string; imageHash?: string }>> = [];
  const visit = (node: unknown): void => {
    if (Array.isArray(node)) {
      if (node.some((item) => item && typeof item === 'object' && ['text', 'image'].includes((item as { type?: string }).type ?? ''))) {
        const blocks = node.filter((item) => item && typeof item === 'object' && ['text', 'image'].includes((item as { type?: string }).type ?? '')) as Array<{ type: string; text?: string; data?: string }>;
        if (blocks.some((block) => block.type === 'image')) {
          found.push(blocks.map((block) => block.type === 'image'
          ? { type: 'image', mimeType: (block as { mimeType?: string }).mimeType, imageHash: createHash('sha256').update(Buffer.from(block.data ?? '', 'base64')).digest('hex') }
            : { type: 'text', text: block.text }));
        }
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

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TMUX_IMAGE_PROBE_LOG;
  if (!logPath) throw new Error('PI_TMUX_IMAGE_PROBE_LOG is required');
  const log = (event: object) => appendFileSync(logPath, JSON.stringify(event) + '\n');
  const faux = fauxProvider({
    provider: 'tool-ui-image-probe',
    models: [{ id: 'local', input: ['text', 'image'] }],
  });
  faux.setResponses([
    ...(process.env.PI_TMUX_IMAGE_ORDER_PROBE === '1'
      ? [
          fauxAssistantMessage(fauxToolCall('image-order-probe', {}, { id: 'image-order-probe' }), { stopReason: 'toolUse' }),
          (context: { messages: unknown }) => {
            log({ event: 'model_payload_after_tool', contentSequences: contentSequences(context.messages) });
            return fauxAssistantMessage('TMUX_IMAGE_ORDER_PROBE_DONE');
          },
        ]
      : [
          fauxAssistantMessage(fauxToolCall('read', { path: 'fixture.png' }, { id: 'read-image-probe' }), { stopReason: 'toolUse' }),
          fauxAssistantMessage('TMUX_IMAGE_PROBE_DONE'),
          fauxAssistantMessage(fauxToolCall('read', { path: 'fixture-next.png' }, { id: 'read-image-probe-next' }), { stopReason: 'toolUse' }),
          fauxAssistantMessage('TMUX_IMAGE_PROBE_NEXT_DONE'),
        ]),
  ]);
  pi.registerProvider(faux.provider);

  pi.registerTool({
    name: 'image-order-probe',
    label: 'Image order probe',
    description: 'Return a deterministic mixed text and image result for renderer testing.',
    parameters: { type: 'object', properties: {}, additionalProperties: false } as any,
    renderShell: 'self',
    renderCall: () => new Text('IMAGE_ORDER_CALL', 0, 0),
    renderResult(result, _options, _theme, context: any) {
      const imageBlocks = result.content.filter((block) => block.type === 'image');
      log({
        event: 'image_order_result',
        toolCallId: context.toolCallId,
        kinds: result.content.map((block) => block.type),
        text: result.content.filter((block) => block.type === 'text').map((block) => block.text),
        mimeTypes: imageBlocks.map((block) => block.mimeType),
        imageHashes: imageBlocks.map((block) => createHash('sha256').update(Buffer.from(block.data, 'base64')).digest('hex')),
      });
      const output = new Container();
      for (const block of result.content) {
        if (block.type === 'text') output.addChild(new Text(block.text, 0, 0));
        if (block.type === 'image') {
          const preview = (context as typeof context & {
            createImagePreview?: (data: string, mimeType: string, widthCells?: number) => import('@earendil-works/pi-tui').Component | undefined;
          }).createImagePreview?.(block.data, block.mimeType);
          if (preview) {
            output.addChild(new Spacer(1));
            output.addChild(preview);
          } else {
            output.addChild(new Text('IMAGE_PREVIEW_UNAVAILABLE', 0, 0));
          }
        }
      }
      return output;
    },
    async execute() {
      const first = readFileSync('fixture.png').toString('base64');
      const second = readFileSync('fixture-next.png').toString('base64');
      return {
        details: {},
        content: [
          { type: 'text', text: 'ORDER_TEXT_BEFORE' },
          { type: 'image', mimeType: 'image/png', data: first },
          { type: 'text', text: 'ORDER_TEXT_MIDDLE' },
          { type: 'image', mimeType: 'image/png', data: second },
          { type: 'text', text: 'ORDER_TEXT_AFTER' },
        ],
      };
    },
  });

  pi.registerCommand('tmux-image-probe-overlay', {
    description: 'Cover the preview with a Pi overlay. Press Escape to close.',
    async handler(_args, ctx) {
      if (ctx.mode !== 'tui') return;
      await ctx.ui.custom<void>((tui, _theme, _keys, done) => ({
        render(width) {
          const rows = Math.max(1, tui.terminal.rows - 8);
          const title = 'TMUX_IMAGE_OVERLAY';
          return Array.from({ length: rows }, (_, row) => {
            const text = row === 0 ? title : row === rows - 1 ? 'Escape to close' : '';
            return `\x1b[48;2;65;45;105m${text.slice(0, width).padEnd(width)}\x1b[49m`;
          });
        },
        handleInput(data) {
          if (matchesKey(data, 'escape')) done();
        },
        invalidate() {},
      }), { overlay: true, overlayOptions: { col: 0, row: 3, width: 38, maxHeight: '90%' } });
    },
  });

  const switchTarget = process.env.PI_TMUX_IMAGE_SWITCH_TARGET;
  const navigateTree = process.env.PI_TMUX_IMAGE_TREE === '1';
  let savedLeaf: string | null = null;
  if (switchTarget || navigateTree) {
    pi.registerCommand('tmux-image-probe-switch', {
      description: 'Switch between the probe session and a fresh session.',
      async handler(args, ctx) {
        const target = args.trim();
        if (navigateTree && (target === 'empty' || target === 'history')) {
          if (target === 'empty') savedLeaf = ctx.sessionManager.getLeafId();
          const id = target === 'empty'
            ? ctx.sessionManager.getBranch().find((entry) => entry.type === 'message' && entry.message.role === 'user')?.id
            : savedLeaf;
          if (!id) throw new Error('Missing tree navigation target');
          const result = await ctx.navigateTree(id, { summarize: false });
          ctx.ui.notify(target === 'empty' ? 'TMUX_PROBE_EMPTY_SESSION' : 'TMUX_PROBE_RESTORED_TREE');
          log({ event: 'switch', target, cancelled: result.cancelled });
          return;
        }
        if (target === 'empty') {
          const result = await ctx.newSession({
            withSession: async (next) => { next.ui.notify('TMUX_PROBE_EMPTY_SESSION'); },
          });
          log({ event: 'switch', target: 'empty', cancelled: result.cancelled });
        } else if (target === 'history' && switchTarget) {
          const result = await ctx.switchSession(switchTarget);
          log({ event: 'switch', target: 'history', cancelled: result.cancelled });
        }
      },
    });
  }

  pi.on('tool_call', (event) => {
    if (event.toolName === 'read') log({ event: 'read' });
  });
  pi.on('before_provider_request', (event) => {
    const payload = JSON.stringify(event.payload);
    const imageHashes = [...payload.matchAll(/"data":"([A-Za-z0-9+/=]+)"/g)]
      .map((match) => createHash('sha256').update(Buffer.from(match[1]!, 'base64')).digest('hex'));
    log({ event: 'provider_request', payloadHash: createHash('sha256').update(payload).digest('hex'), imageHashes, contentSequences: contentSequences(event.payload) });
  });
  pi.on('session_start', (_event, ctx) => {
    log({ event: 'start', mode: ctx.mode });
  });

  pi.registerToolRenderer((tool, next) => {
    const original = next();
    if (!original) return original;
    if (tool !== 'read') return original;
    return {
      ...original,
      renderResult(result, options, _theme, context) {
        const imageBlocks = result.content.filter((block) => block.type === 'image');
        log({
          event: 'result',
          toolCallId: context.toolCallId,
          partial: options.isPartial,
          expanded: context.expanded,
          showImages: context.showImages,
          kinds: result.content.map((block) => block.type),
          mimeTypes: imageBlocks.map((block) => block.mimeType),
        });
        if (process.env.PI_TMUX_IMAGE_PROBE_LINE === '1' && !options.isPartial && imageBlocks.length > 0) {
          log({ event: 'line', placeholderWidth: visibleWidth(placeholder), dcsWidth: visibleWidth(wrappedPlacement) });
          return { render: () => ['TMUX_IMAGE_PROBE_RESULT', wrappedPlacement, placeholder], invalidate() {} };
        }
        return { render: () => ['TMUX_IMAGE_PROBE_RESULT'], invalidate() {} };
      },
    };
  });
}
