import { appendFileSync } from 'node:fs';
import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from '@earendil-works/pi-ai';

export default function (pi: ExtensionAPI) {
  const path = process.env.PI_F4_HEAP_LOG!;
  const collect = (globalThis as { gc?: () => void }).gc;
  if (!collect) throw new Error('需要 --expose-gc');
  const log = (event: object) => appendFileSync(path, JSON.stringify(event) + '\n');
  const provider = fauxProvider({ provider: 'f4-heap', models: [{ id: 'local' }] });
  const responses = [];
  for (let i = 0; i < 1000; i++) {
    responses.push(fauxAssistantMessage(fauxToolCall('bash', { command: "printf 'heap-fixture\\n'; sleep 0.15" }, { id: `heap-${i}` }), { stopReason: 'toolUse' }));
    if (i % 20 === 19) responses.push(fauxAssistantMessage('HEAP_BATCH_DONE'));
  }
  provider.setResponses(responses);
  pi.registerProvider(provider.provider);
  const interval = globalThis.setInterval;
  const clear = globalThis.clearInterval;
  const timers = new Set<ReturnType<typeof setInterval>>();
  let starts = 0, ticks = 0, count = 0, active = 0, peak = 0;
  globalThis.setInterval = ((handler: (...args: unknown[]) => void, ms?: number, ...args: unknown[]) => {
    if (handler.name !== 'bashAnimationTick') return interval(handler, ms, ...args);
    starts++;
    const timer = interval((...values: unknown[]) => { ticks++; handler(...values); }, ms, ...args);
    timers.add(timer);
    return timer;
  }) as typeof setInterval;
  globalThis.clearInterval = ((timer: ReturnType<typeof setInterval>) => { timers.delete(timer); clear(timer); }) as typeof clearInterval;
  pi.on('session_shutdown', () => { log({ shutdownTimers: timers.size }); globalThis.setInterval = interval; globalThis.clearInterval = clear; });
  pi.on('tool_execution_start', e => { if (e.toolName === 'bash') peak = Math.max(peak, ++active); });
  pi.on('tool_execution_end', e => {
    if (e.toolName === 'bash') {
      if (e.isError) log({ error: e.toolCallId });
      active--; count++;
    }
  });
  const sample = () => {
    collect(); collect();
    const { heapUsed, rss } = process.memoryUsage();
    log({ count, active, peak, timers: timers.size, starts, ticks, heapUsed, rss });
  };
  pi.on('session_start', () => sample());
  pi.on('agent_settled', () => {
    setImmediate(() => {
      if (count % 100 === 0) sample();
      if (count < 1000 && count > 0 && count % 20 === 0) pi.sendUserMessage('Continue the offline heap fixture');
    });
  });
}
