import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from '@earendil-works/pi-ai';

export default function (pi: ExtensionAPI) {
  const command = 'for i in $(seq 1 60); do printf "LINE_%02d\\n" "$i"; done';
  const faux = fauxProvider({ provider: 'card-layout-click', models: [{ id: 'local' }] });
  faux.setResponses([
    fauxAssistantMessage(fauxToolCall('bash', { command }, { id: 'click-bash' }), { stopReason: 'toolUse' }),
    fauxAssistantMessage('CLICK_DONE'),
  ]);
  pi.registerProvider(faux.provider);
}
