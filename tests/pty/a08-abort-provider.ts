import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from '@earendil-works/pi-ai';

export default function (pi: ExtensionAPI): void {
  const faux = fauxProvider({ provider: 'a08-abort', models: [{ id: 'local' }] });
  faux.setResponses([
    fauxAssistantMessage(fauxToolCall('bash', { command: 'sleep 30; echo SHOULD_NOT > count.txt' }, { id: 'a08-abort' }), { stopReason: 'toolUse' }),
    fauxAssistantMessage('A08_ABORT_DONE'),
  ]);
  pi.registerProvider(faux.provider);
}
