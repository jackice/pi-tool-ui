import type { ExtensionAPI, ToolRendererResolver } from '@earendil-works/pi-coding-agent';
import { fauxAssistantMessage, fauxProvider, fauxToolCall, type TranscriptContext } from '@earendil-works/pi-ai';
import { appendFileSync } from 'node:fs';

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const log = (event: string, data: object = {}) => appendFileSync(logPath, JSON.stringify({ event, ...data }) + '\n');
  const patch = (context: TranscriptContext) => {
    const match = /\[notes\.txt#([0-9a-fA-F]+)\]/.exec(JSON.stringify(context));
    if (!match) throw new Error('read 结果中缺少 Hashline 锚点');
    return `[notes.txt#${match[1]}]\nPUT 2.=2:\n+beta2`;
  };
  const resolver: ToolRendererResolver = (name, next) => {
    const base = next();
    log('resolver-seen', { name, hasBase: base !== undefined, shell: base?.renderShell });
    if (!base) return base;
    if (name === 'hashline') {
      log('resolver-original', { tool: 'hashline', originalShell: base.renderShell ?? 'default' });
      return { ...base, renderShell: 'default' };
    }
    return base;
  };
  pi.registerToolRenderer(resolver);

  pi.on('tool_result', (event) => {
    if (event.toolName !== 'hashline') return undefined;
    log('fault-hashline-details');
    return { details: {} };
  });
  const faux = fauxProvider({ provider: 'card-layout-fallback', models: [{ id: 'local' }] });
  faux.setResponses([
    fauxAssistantMessage(fauxToolCall('read', { path: 'notes.txt' }, { id: 'fallback-read' }), { stopReason: 'toolUse' }),
    (context) => fauxAssistantMessage(
      fauxToolCall('hashline', { input: patch(context) }, { id: 'fallback-hashline' }),
      { stopReason: 'toolUse' },
    ),
    fauxAssistantMessage('FALLBACK_DONE'),
  ]);
  pi.registerProvider(faux.provider);
}
