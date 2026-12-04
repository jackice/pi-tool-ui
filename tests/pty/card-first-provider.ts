import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { Text, type Component, type TuiMouseEvent, type TuiMouseEventResult } from '@earendil-works/pi-tui';
import { appendFileSync } from 'node:fs';
import { fauxProvider, fauxAssistantMessage, fauxToolCall } from '@earendil-works/pi-ai';

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const tool = process.env.PI_CF_TOOL;
  if (tool !== 'write' && tool !== 'bash' && tool !== 'multi') throw new Error('PI_CF_TOOL must be write, bash or multi');
  const start = process.hrtime.bigint();
  let cycle = 0;
  const log = (entry: object) => appendFileSync(logPath, JSON.stringify({ ...entry, elapsedMs: Number(process.hrtime.bigint() - start) / 1e6 }) + '\n');
  const streamed = process.env.PI_CF_FAST !== '1';
  const scenario = process.env.PI_CF_CASE ?? 'success';
  const faux = fauxProvider({
    provider: 'tool-ui-card-first',
    models: [{ id: 'local' }],
    ...(streamed ? { tokensPerSecond: 20, tokenSize: { min: 1, max: 2 } } : {}),
  });
  if (tool === 'multi') {
    const count = Number(process.env.PI_CF_CALLS ?? '100');
    const responses = [];
    for (let index = 0; index < count; index++) {
      const target = index % 2 === 0 ? 'bash' : 'write';
      const call = target === 'bash'
        ? fauxToolCall('bash', { command: 'true' }, { id: `multi-bash-${index}` })
        : fauxToolCall('write', { path: `multi-${index}.txt`, content: `value ${index}\n` }, { id: `multi-write-${index}` });
      responses.push(fauxAssistantMessage(call, { stopReason: 'toolUse' }));
    }
    responses.push(fauxAssistantMessage('CARD_FIRST_DONE'));
    faux.setResponses(responses);
  } else {
    const call = tool === 'write'
      ? fauxToolCall('write', {
          path: scenario === 'error' ? 'dir' : 'cf.txt',
          content: scenario === 'empty' ? '' : Array.from({ length: 12 }, (_, index) => `line ${index + 1}`).join('\n'),
        }, { id: 'card-first-write' })
      : fauxToolCall('bash', {
          command: scenario === 'error'
            ? 'sh -c "exit 3"'
            : scenario === 'empty' ? 'true' : "printf 'cf-line-1\\ncf-line-2\\n'",
        }, { id: 'card-first-bash' });
    faux.setResponses([
      fauxAssistantMessage(call, { stopReason: 'toolUse' }),
      fauxAssistantMessage('CARD_FIRST_DONE'),
    ]);
  }
  pi.registerProvider(faux.provider);

  pi.registerToolRenderer((name, next) => {
    const original = next();
    log({ event: 'resolver', name, downstream: original !== undefined });
    const selected = tool === 'multi' ? (name === 'write' || name === 'bash') : name === tool;
    if (!selected || !original) return original;
    const measured = (component: Component, slot: 'call' | 'result', phase: string, callId: string, cycleId: number) => ({
      render(width: number) {
        const rows = component.render(width);
        const text = rows.join('\n');
        log({
          event: 'frame',
          tool: name,
          callId,
          cycle: cycleId,
          slot,
          phase,
          width,
          height: rows.length,
          box: text.includes('╭'),
          bare: rows.length > 0 && !text.includes('╭'),
        });
        return rows;
      },
      invalidate: () => component.invalidate?.(),
      handleMouse: (event: TuiMouseEvent): TuiMouseEventResult | undefined => component.handleMouse?.(event),
    });
    return {
      ...original,
      renderCall(args, theme, context) {
        cycle += 1;
        log({
          event: 'callback',
          slot: 'call',
          argsComplete: context.argsComplete === true,
          executionStarted: context.executionStarted === true,
          args,
        });
        const component = original.renderCall?.(args, theme, context) ?? new Text('CARD_CALL', 0, 0);
        return measured(component as Component, 'call', 'call', context.toolCallId, cycle);
      },
      renderResult(result, options, theme, context) {
        log({ event: 'callback', slot: 'result', partial: options.isPartial, error: context.isError === true });
        const component = original.renderResult?.(result, options, theme, context) ?? new Text('CARD_RESULT', 0, 0);
        return measured(component as Component, 'result', options.isPartial ? 'partial' : 'final', context.toolCallId, cycle);
      },
    };
  });
}
