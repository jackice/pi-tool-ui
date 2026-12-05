import type { ExtensionAPI, ToolRendererResolver } from '@earendil-works/pi-coding-agent';
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from '@earendil-works/pi-ai';
import { appendFileSync } from 'node:fs';

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const log = (event: string, data: object = {}) => appendFileSync(logPath, JSON.stringify({ event, ...data }) + '\n');
  const mode = process.env.PI_CARD_LAYOUT_FAULT ?? 'missing-result';

  pi.on('tool_call', (event) => {
    if (event.toolName === 'read') log('tool-call', { toolCallId: event.toolCallId, tool: 'read' });
  });

  // 位于 pi-tool-ui 内层：修改该工具注册的原始渲染定义。
  const resolver: ToolRendererResolver = (name, next) => {
    const base = next();
    if (!base || name !== 'read') return base;
    log('fault-applied', { mode, originalShell: base.renderShell ?? 'default' });
    if (mode === 'missing-result') return { ...base, renderResult: undefined };
    if (mode === 'throw-result') {
      return { ...base, renderResult: () => { throw new Error('faulted original renderResult'); } };
    }
    if (mode === 'empty-result') {
      return { ...base, renderResult: () => ({ render: () => [], invalidate() {} }) };
    }
    return base;
  };
  pi.registerToolRenderer(resolver);

  const faux = fauxProvider({ provider: 'card-layout-fault', models: [{ id: 'local' }] });
  faux.setResponses([
    fauxAssistantMessage(fauxToolCall('read', { path: 'pixel.png' }, { id: 'fault-read' }), { stopReason: 'toolUse' }),
    fauxAssistantMessage('FAULT_DONE'),
  ]);
  pi.registerProvider(faux.provider);
}
