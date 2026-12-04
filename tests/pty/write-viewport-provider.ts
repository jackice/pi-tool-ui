import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { Text, type Component, type TuiMouseEvent, type TuiMouseEventResult } from '@earendil-works/pi-tui';
import { appendFileSync } from 'node:fs';
import { fauxProvider, fauxAssistantMessage, fauxToolCall } from '@earendil-works/pi-ai';

interface FrameLog {
  event: 'frame';
  slot: 'call' | 'result';
  phase: string;
  width: number;
  height: number;
  elapsedMs: number;
}

const lines = Array.from({ length: 48 }, (_, index) => {
  const number = index + 1;
  return index % 6 === 0 ? `line ${number} ${'x'.repeat(150)}` : `line ${number}`;
});

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const start = process.hrtime.bigint();
  const log = (entry: object) => appendFileSync(logPath, JSON.stringify({ ...entry, elapsedMs: Number(process.hrtime.bigint() - start) / 1e6 }) + '\n');
  const faux = fauxProvider({
    provider: 'tool-ui-viewport',
    models: [{ id: 'local' }],
    tokensPerSecond: Number(process.env.PI_WRITE_TOKENS ?? '80'),
    tokenSize: { min: 1, max: 2 },
  });
  faux.setResponses([
    fauxAssistantMessage(
      fauxToolCall('write', { path: 'viewport.txt', content: lines.join('\n') }, { id: 'write-viewport' }),
      { stopReason: 'toolUse' },
    ),
    fauxAssistantMessage('VIEWPORT_DONE'),
  ]);
  pi.registerProvider(faux.provider);

  pi.registerToolRenderer((tool, next) => {
    const original = next();
    log({ event: 'resolver', tool, downstream: original !== undefined });
    if (tool !== 'write' || !original) return original;
    const measured = (component: Component, slot: 'call' | 'result', phase: string) => ({
      render(width: number) {
        const rows = component.render(width);
        const frame: FrameLog = { event: 'frame', slot, phase, width, height: rows.length, elapsedMs: 0 };
        log(frame);
        return rows;
      },
      invalidate: () => component.invalidate?.(),
      handleMouse: (event: TuiMouseEvent): TuiMouseEventResult | undefined => component.handleMouse?.(event),
    });
    return {
      ...original,
      renderCall(args, theme, context) {
        const phase = context.argsComplete ? 'call-args-complete' : 'call-args';
        log({ event: 'callback', slot: 'call', phase, argsComplete: context.argsComplete, isPartial: context.isPartial, executionStarted: context.executionStarted });
        const component = original.renderCall?.(args, theme, context) ?? new Text('WRITE_CALL', 0, 0);
        return measured(component as never, 'call', phase);
      },
      renderResult(result, options, theme, context) {
        const phase = !options.isPartial
          ? context.isError ? 'result-error' : 'result-final'
          : context.argsComplete ? 'result-args-complete' : 'result-partial';
        log({ event: 'callback', slot: 'result', phase, isPartial: options.isPartial, isError: context.isError, argsComplete: context.argsComplete });
        const component = original.renderResult?.(result, options, theme, context) ?? new Text('WRITE_RESULT', 0, 0);
        return measured(component as never, 'result', phase);
      },
    };
  });
}
