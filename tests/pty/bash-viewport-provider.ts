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
  const mode = process.env.PI_BASH_INVALIDATE_PROBE;
  const glyphProbe = mode === 'glyph';
  const transition = mode === 'transition';
  const approval = mode === 'approval';
  const workloads: Record<string, string> = {
    silent: 'sleep 5',
    packets: 'ping -i 0.15 -c 20 127.0.0.1',
    large: "for i in $(seq 1 1000); do echo OUT-$i; echo ERR-$i >&2; done; sleep 1",
    error: "printf 'BEFORE-ERROR\\n'; sleep 1; exit 1",
    fold: "seq 1 35; sleep 4",
    narrow: 'sleep 1',
  };
  const workload = workloads[process.env.PI_BASH_PROBE_WORKLOAD ?? ''];
  const budget = mode === 'budget-on' || mode === 'budget-off' || transition || approval;
  let insideAnimationTick = false;
  const measuredWrappers = new WeakSet<object>();
  const probeInvalidate = mode === '1' || glyphProbe || budget;
  const cardCount = Number(process.env.PI_BASH_PROBE_CARDS ?? 1);
  const glyphs = ['⠋', '⠙', '⠹'];
  let glyphUntil = 0;
  let prepared: { component: Component; width: number; rows: readonly string[]; footer: number } | undefined;
  let scheduled = false;
  let pulse = 0;
  const generations = new WeakMap<Component, number>();
  let nextGeneration = 0;
  const watchedViews = new WeakSet<object>();
  const watchedRuntimes = new WeakSet<object>();
  const stateValue = (state: Record<PropertyKey, unknown>, description: string) => {
    const key = Object.getOwnPropertySymbols(state).find((item) => item.description === description);
    return key === undefined ? undefined : state[key];
  };
  if (probeInvalidate) {
    const stdout = process.stdout;
    const write = stdout.write;
    stdout.write = function (...args: Parameters<typeof write>) {
      const result = Reflect.apply(write, stdout, args) as boolean;
      const chunk = String(args[0]);
      if (chunk.includes('\x1b[?2026h') && chunk.includes('\x1b[?2026l')) {
        const footers = chunk.split('\n').filter((row) => row.includes('╰') && row.includes('╯'));
        log({ event: 'terminal-draw', pulse, footerCount: footers.length,
          glyphs: glyphs.filter((glyph) => footers.some((row) => row.includes(glyph))).join('') });
      }
      return result;
    } as typeof write;
    pi.on('session_shutdown', () => { stdout.write = write; });
  }
  if (budget) {
    const interval = globalThis.setInterval;
    const clear = globalThis.clearInterval;
    const timers = new Set<ReturnType<typeof setInterval>>();
    let tick = 0;
    globalThis.setInterval = ((handler: (...args: unknown[]) => void, delay?: number, ...args: unknown[]) => {
      if (handler.name !== 'bashAnimationTick') return interval(handler, delay, ...args);
      log({ event: 'animation-timer' });
      const timer = interval((...values: unknown[]) => {
        log({ event: 'animation-tick', tick: ++tick });
        insideAnimationTick = true;
        try { handler(...values); } finally { insideAnimationTick = false; }
      }, delay, ...args);
      timers.add(timer);
      return timer;
    }) as typeof setInterval;
    globalThis.clearInterval = ((timer: ReturnType<typeof setInterval>) => {
      if (timers.delete(timer)) log({ event: 'animation-timer-stop' });
      clear(timer);
    }) as typeof clearInterval;
    pi.on('session_shutdown', () => { globalThis.setInterval = interval; globalThis.clearInterval = clear; });
    pi.on('tool_execution_start', ({ toolCallId }) => { log({ event: 'execution-start', toolCallId }); });
    pi.on('tool_execution_end', ({ toolCallId }) => { log({ event: 'execution-end', toolCallId }); });
  }
  faux.setResponses([
    fauxAssistantMessage(
      workload ? fauxToolCall('bash', { command: workload }, { id: 'workload' }) :
      approval ? fauxToolCall('bash', { command: "sh -c 'echo run >> count.txt; echo GATE_RUNNING; sleep 1'" }, { id: 'approval-animation' }) :
      transition ? fauxToolCall('bash', {
        command: "printf '%s%s\\n' STREAM_ FIRST; sleep 1; printf '%s%s\\n' STREAM_ SECOND >&2; sleep 1; printf '%s%s\\n' FORCE_ FALLBACK; sleep 1; printf '%s%s\\n' STREAM_ RECOVER; sleep 1",
      }, { id: 'transition' }) : budget ? Array.from({ length: cardCount }, (_, index) =>
        fauxToolCall('bash', { command: `echo quiet-start-${index}; sleep 4; echo quiet-end-${index}` }, { id: `budget-${index}` })) :
        fauxToolCall('bash', { command: probeInvalidate ? 'echo quiet-start; sleep 2; echo quiet-end' : 'for i in $(seq 1 60); do echo line $i; sleep 0.02; done' }, { id: 'bash-viewport' }),
      { stopReason: 'toolUse' },
    ),
    fauxAssistantMessage(process.env.PI_BASH_PROBE_WORKLOAD === 'narrow' ? 'END' : 'BASH_VIEWPORT_DONE'),
  ]);
  pi.registerProvider(faux.provider);

  pi.registerToolRenderer((tool, next) => {
    const original = next();
    log({ event: 'resolver', tool, downstream: original !== undefined });
    if (tool !== 'bash' || !original) return original;
    const measured = (component: Component, partial: boolean, error: boolean, invalidate: () => void, generation: number) => ({
      render(width: number) {
        const glyph = glyphs[pulse - 1];
        const reuse = glyphProbe && partial && !error && glyph !== undefined && performance.now() < glyphUntil &&
          prepared?.component === component && prepared.width === width ? prepared : undefined;
        let rows: readonly string[];
        if (reuse) {
          const patched = reuse.rows.slice();
          const last = patched.length - 1;
          const footer = patched[last]!;
          patched[last] = footer.slice(0, reuse.footer) + glyph + footer.slice(reuse.footer + 1);
          rows = patched;
        } else {
          rows = component.render(width);
          if (glyphProbe) {
            const footer = rows.at(-1)?.lastIndexOf('●') ?? -1;
            prepared = partial && !error && footer >= 0 ? { component, width, rows, footer } : undefined;
          }
        }
        const frame: FrameLog = { event: 'frame', width, height: rows.length, partial, error };
        log({ ...frame, pulse, generation, ...(probeInvalidate ? { rows } : {}) });
        if (probeInvalidate && !budget && !scheduled && partial && rows.some((row) => row.includes('quiet-start'))) {
          scheduled = true;
          for (const index of [1, 2, 3]) setTimeout(() => {
            pulse = index;
            glyphUntil = performance.now() + 170;
            log({ event: 'pulse', pulse });
            invalidate();
          }, index * 180);
        }
        return rows;
      },
      invalidate: () => {
        log({ event: 'invalidate-component', pulse, generation });
        component.invalidate?.();
      },
      handleMouse: (event: TuiMouseEvent): TuiMouseEventResult | undefined => component.handleMouse?.(event),
    });
    return {
      ...original,
      renderResult(result, options, theme, context) {
        const upstreamInvalidate = context.invalidate;
        const measuredContext = budget && upstreamInvalidate ? { ...context, invalidate: () => {
          log({ event: insideAnimationTick ? 'card-invalidate' : 'host-invalidate', toolCallId: context.toolCallId });
          upstreamInvalidate();
        } } : context;
        const component = (original.renderResult?.(result, options, theme, measuredContext) ?? new Text('BASH_RESULT', 0, 0)) as Component;
        const generation = generations.get(component) ?? ++nextGeneration;
        generations.set(component, generation);
        if (probeInvalidate) {
          const pair = stateValue(context.state, 'pi-tool-ui-bash-pair') as {
            wrapRows?: (rows: readonly string[], width: number) => readonly string[];
          } | undefined;
          const wrap = pair?.wrapRows;
          if (pair && wrap && !measuredWrappers.has(wrap)) {
            const measuredWrap = (rows: readonly string[], width: number) => {
              if (insideAnimationTick) log({ event: 'tick-wrap', rows: rows.length });
              return wrap(rows, width);
            };
            measuredWrappers.add(measuredWrap);
            pair.wrapRows = measuredWrap;
          }
          type OmpView = { renderOmp(width: number): readonly string[] };
          const cached = stateValue(context.state, 'pi-tool-ui-bash') as { view?: OmpView } | undefined;
          const view = cached?.view;
          if (view && !watchedViews.has(view) && typeof view.renderOmp === 'function') {
            watchedViews.add(view);
            const render = view.renderOmp;
            let body: { width: number; rows: readonly string[] } | undefined;
            const forceFallback = transition && options.isPartial && result.content.some((part) =>
              part.type === 'text' && part.text.trimEnd().endsWith('\nFORCE_FALLBACK'));
            view.renderOmp = function (width) {
              if (forceFallback) {
                log({ event: 'forced-fallback', generation, width });
                throw new Error('测试夹具：强制 Bash 视图回退');
              }
              if (glyphProbe && performance.now() < glyphUntil && prepared?.component === component && body?.width === width) {
                return body.rows;
              }
              const rows = render.call(this, width);
              if (glyphProbe) body = { width, rows };
              log({ event: 'body-render', pulse, generation, width });
              return rows;
            };
          }
          const runtime = stateValue(context.state, 'pi-tool-ui-bash-viewport') as { width: number; height: number } | undefined;
          if (runtime && !watchedRuntimes.has(runtime)) {
            watchedRuntimes.add(runtime);
            let height = runtime.height;
            Object.defineProperty(runtime, 'height', {
              enumerable: true,
              get: () => height,
              set(value: number) {
                height = value;
                if (value > 0) log({ event: 'viewport-commit', pulse, width: runtime.width, height: value });
              },
            });
          }
        }
        log({ event: 'callback', partial: options.isPartial, expanded: options.expanded, error: context.isError === true, pulse, generation });
        return measured(component, options.isPartial, context.isError === true, () => context.invalidate(), generation);
      },
    };
  });
}
