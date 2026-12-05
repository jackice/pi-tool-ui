import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxAssistantMessage, fauxProvider, fauxToolCall, type TranscriptContext } from '@earendil-works/pi-ai';
import { appendFileSync } from 'node:fs';

const TOOLS = ['bash', 'read', 'write', 'edit', 'hashline'] as const;

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const log = (event: string, data: object = {}) => appendFileSync(logPath, JSON.stringify({ event, ...data }) + '\n');
  const fixedShell = process.env.PI_CARD_LAYOUT_ORIGINAL_SHELL ?? 'real';
  const flip = process.env.PI_CARD_LAYOUT_FLIP === '1';

  pi.on('tool_call', (event) => {
    if ((TOOLS as readonly string[]).includes(event.toolName)) {
      log('tool-call', {
        toolCallId: event.toolCallId,
        tool: event.toolName,
      });
    }
  });

  // 本解析器位于 pi-tool-ui 之后，next() 返回各扩展注册工具的原始渲染定义。
  pi.registerToolRenderer((name, next) => {
    const base = next();
    if (!base || !(TOOLS as readonly string[]).includes(name)) return base;
    const originalShell = base.renderShell ?? 'default';
    let override: 'default' | 'self' | undefined;
    if (fixedShell !== 'real') override = fixedShell as 'default' | 'self';
    else if (flip) override = originalShell === 'self' ? 'default' : 'self';
    log('resolver-original', {
      tool: name,
      originalShell,
      override: override ?? null,
      hasCall: typeof base.renderCall === 'function',
      hasResult: typeof base.renderResult === 'function',
    });
    return override === undefined ? base : { ...base, renderShell: override } as typeof base;
  });

  const patch = (context: TranscriptContext) => {
    const text = JSON.stringify(context);
    const match = /\[anchor\.txt#([0-9a-fA-F]+)\]/.exec(text);
    if (!match) throw new Error('read 结果中缺少 Hashline 锚点');
    return `[anchor.txt#${match[1]}]\nPUT 2.=2:\n+beta2`;
  };

  const parallel = process.env.PI_CARD_LAYOUT_PARALLEL === '1';
  const first = parallel
    ? fauxAssistantMessage([
        fauxToolCall('read', { path: 'anchor.txt' }, { id: 'card-layout-read' }),
        fauxToolCall('bash', { command: 'printf CARD_LAYOUT_BASH' }, { id: 'card-layout-bash' }),
        fauxToolCall('write', { path: 'written.txt', content: 'hello\nworld\n' }, { id: 'card-layout-write' }),
        fauxToolCall('edit', { path: 'notes.txt', oldText: 'beta', newText: 'beta2' }, { id: 'card-layout-edit' }),
      ], { stopReason: 'toolUse' })
    : fauxAssistantMessage(fauxToolCall('read', { path: 'anchor.txt' }, { id: 'card-layout-read' }), { stopReason: 'toolUse' });
  const middle = parallel ? [] : [
    fauxAssistantMessage(fauxToolCall('bash', { command: 'printf CARD_LAYOUT_BASH' }, { id: 'card-layout-bash' }), { stopReason: 'toolUse' }),
    fauxAssistantMessage(fauxToolCall('write', { path: 'written.txt', content: 'hello\nworld\n' }, { id: 'card-layout-write' }), { stopReason: 'toolUse' }),
    fauxAssistantMessage(fauxToolCall('edit', { path: 'notes.txt', oldText: 'beta', newText: 'beta2' }, { id: 'card-layout-edit' }), { stopReason: 'toolUse' }),
  ];
  const faux = fauxProvider({ provider: 'card-layout-probe', models: [{ id: 'local' }] });
  faux.setResponses([
    first,
    ...middle,
    (context) => fauxAssistantMessage(
      fauxToolCall('hashline', { input: patch(context) }, { id: 'card-layout-hashline' }),
      { stopReason: 'toolUse' },
    ),
    fauxAssistantMessage('CARD_LAYOUT_DONE'),
  ]);
  pi.registerProvider(faux.provider);
}
