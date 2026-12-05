import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from '@earendil-works/pi-ai';

export default function (pi: ExtensionAPI): void {
  const image = process.env.PI_A07_IMAGE;
  if (!image) throw new Error('PI_A07_IMAGE is required');
  const faux = fauxProvider({ provider: 'a07-image', models: [{ id: 'local' }] });
  faux.setResponses([
    fauxAssistantMessage(fauxToolCall('read', { path: image }, { id: 'a07-read' }), { stopReason: 'toolUse' }),
    fauxAssistantMessage('A07_PI_DONE'),
  ]);
  pi.registerProvider(faux.provider);
}
