import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxProvider, fauxAssistantMessage, fauxToolCall } from '@earendil-works/pi-ai';

export default function (pi: ExtensionAPI) {
  const count = Number(process.env.PI_HOT_COUNT ?? '110');
  const faux = fauxProvider({ provider: 'tool-ui-hot', models: [{ id: 'local' }] });
  const responses = [];
  for (let index = 0; index < count; index++) {
    responses.push(fauxAssistantMessage(
      fauxToolCall('bash', { command: `printf 'HOT%s_${index}\\n' 'MARK'` }, { id: `hot-${index}` }),
      { stopReason: 'toolUse' },
    ));
    responses.push(fauxAssistantMessage(`done ${index}`));
  }
  faux.setResponses(responses);
  pi.registerProvider(faux.provider);
}
