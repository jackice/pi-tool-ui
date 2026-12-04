import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { Text, type Component, type TuiMouseEvent, type TuiMouseEventResult } from '@earendil-works/pi-tui';
import { appendFileSync } from 'node:fs';
import { fauxProvider, fauxAssistantMessage, fauxToolCall } from '@earendil-works/pi-ai';

interface FrameLog {
  event: 'frame';
  width: number;
  height: number;
  partial: boolean;
  error: boolean;
}

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const start = process.hrtime.bigint();
  const log = (entry: object) => appendFileSync(logPath, JSON.stringify({ ...entry, elapsedMs: Number(process.hrtime.bigint() - start) / 1e6 }) + '\n');
  const faux = fauxProvider({ provider: 'tool-ui-bash-viewport', models: [{ id: 'local' }] });
  faux.setResponses([
    fauxAssistantMessage(
      fauxToolCall('bash', { command: 'for i in $(seq 1 60); do echo line $i; sleep 0.02; done' }, { id: 'bash-viewport' }),
      { stopReason: 'toolUse' },
    ),
    fauxAssistantMessage('BASH_VIEWPORT_DONE'),
  ]);
  pi.registerProvider(faux.provider);

  pi.registerToolRenderer((tool, next) => {
    const original = next();
    log({ event: 'resolver', tool, downstream: original !== undefined });
    if (tool !== 'bash' || !original) return original;
    const measured = (component: Component, partial: boolean, error: boolean) => ({
      render(width: number) {
        const rows = component.render(width);
        const frame: FrameLog = { event: 'frame', width, height: rows.length, partial, error };
        log(frame);
        return rows;
      },
      invalidate: () => component.invalidate?.(),
      handleMouse: (event: TuiMouseEvent): TuiMouseEventResult | undefined => component.handleMouse?.(event),
    });
    return {
      ...original,
      renderResult(result, options, theme, context) {
        log({ event: 'callback', partial: options.isPartial, error: context.isError === true });
        const component = original.renderResult?.(result, options, theme, context) ?? new Text('BASH_RESULT', 0, 0);
        return measured(component as Component, options.isPartial, context.isError === true);
      },
    };
  });
}
