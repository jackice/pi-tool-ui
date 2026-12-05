import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxAssistantMessage, fauxProvider, fauxToolCall, type FauxProviderHandle } from '@earendil-works/pi-ai';
import { appendFileSync } from 'node:fs';


export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const log = (event: string, data: object = {}) => appendFileSync(logPath, JSON.stringify({ event, ...data }) + '\n');
  const store = globalThis as unknown as Record<symbol, { faux?: FauxProviderHandle; initialized?: boolean }>;
  const state = (store[Symbol.for('card-layout-pad')] ??= {});
  const faux = (state.faux ??= fauxProvider({ provider: 'card-layout-pad', models: [{ id: 'local' }] }));
  if (!state.initialized) {
    state.initialized = true;
    faux.setResponses([
      fauxAssistantMessage(fauxToolCall('bash', { command: 'printf CARD_LAYOUT_PAD_1' }, { id: 'pad-1' }), { stopReason: 'toolUse' }),
      fauxAssistantMessage('PAD_PHASE_1_DONE'),
      fauxAssistantMessage(fauxToolCall('bash', { command: 'printf CARD_LAYOUT_PAD_2' }, { id: 'pad-2' }), { stopReason: 'toolUse' }),
      fauxAssistantMessage('PAD_PHASE_2_DONE'),
      fauxAssistantMessage(fauxToolCall('bash', { command: 'printf CARD_LAYOUT_PAD_3' }, { id: 'pad-3' }), { stopReason: 'toolUse' }),
      fauxAssistantMessage('PAD_PHASE_3_DONE'),
    ]);
  }
  pi.on('tool_call', (event) => {
    if (event.toolName === 'bash') log('tool-call', { toolCallId: event.toolCallId });
  });
  pi.registerProvider(faux.provider);
}
