import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxProvider, fauxAssistantMessage, fauxToolCall } from '@earendil-works/pi-ai';
import { appendFileSync } from 'node:fs';

const stateKey = Symbol('layout-slot-probe');
let frame = 0;
let callInstance = 0;
let resultInstance = 0;

interface ProbeState {
  frame: number;
  resultCommitted: boolean;
  callVisible: boolean;
  callRenders: number;
  resultRenders: number;
  prepare?: (width: number) => string[];
}

const prepareResult = (width: number): string[] => {
  if (process.env.PI_SLOT_FAIL === '1') throw new Error('prepared result failed');
  return [`OMPSLOT_RESULT ${width}`];
};

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const log = (event: string, data: object = {}) => appendFileSync(logPath, JSON.stringify({ event, ...data }) + '\n');
  const faux = fauxProvider({ provider: 'tool-ui-layout-probe', models: [{ id: 'local' }] });
  faux.setResponses([
    fauxAssistantMessage(fauxToolCall('bash', { command: "printf 'first\\n'; sleep 0.5; printf 'second\\n'" }, { id: 'layout-slot-bash' }), { stopReason: 'toolUse' }),
    fauxAssistantMessage('LAYOUT_SLOT_DONE'),
  ]);
  pi.registerProvider(faux.provider);

  pi.registerToolRenderer((tool, next) => {
    const original = next();
    if (tool !== 'bash' || !original) return original;
    return {
      ...original,
      ...(process.env.PI_SLOT_SHELL === 'default' ? {} : { renderShell: 'self' as const }),
      renderCall(args, _theme, context) {
        const state = (context.state[stateKey] ??= {
          frame: ++frame,
          resultCommitted: false,
          callVisible: true,
          callRenders: 0,
          resultRenders: 0,
        }) as ProbeState;
        if (state.resultCommitted) {
          state.frame = ++frame;
          state.resultCommitted = false;
        }
        const instance = ++callInstance;
        log('callback-call', {
          frame: state.frame,
          instance,
          argsComplete: context.argsComplete,
          executionStarted: context.executionStarted,
          isPartial: context.isPartial,
          expanded: context.expanded,
          isError: context.isError,
          outputPad: context.outputPad,
          stateId: state.frame,
          args: JSON.stringify(args).slice(0, 200),
          lastComponent: typeof context.lastComponent,
        });
        state.prepare = prepareResult;
        const bound = state.frame;
        return {
          render: (width: number) => {
            const current = context.state[stateKey] as ProbeState;
            let hidden = false;
            if (current.frame === bound && current.resultCommitted && current.prepare !== undefined) {
              try {
                current.prepare(width);
                hidden = true;
              } catch {
                hidden = false;
              }
            }
            current.callRenders++;
            log('render-call', { frame: current.frame, width, hidden, callRenders: current.callRenders });
            return hidden ? [] : [`OMPSLOT_CALL ${width}`];
          },
          invalidate: () => undefined,
        };
      },
      renderResult(result, options, _theme, context) {
        const state = (context.state[stateKey] ??= {
          frame: ++frame,
          resultCommitted: false,
          callVisible: true,
          callRenders: 0,
          resultRenders: 0,
        }) as ProbeState;
        state.resultCommitted = true;
        const instance = ++resultInstance;
        log('callback-result', {
          frame: state.frame,
          instance,
          isPartial: options.isPartial,
          argsComplete: context.argsComplete,
          executionStarted: context.executionStarted,
          expanded: context.expanded,
          isError: context.isError,
          durationMs: context.durationMs,
          outputPad: context.outputPad,
          content: JSON.stringify(result.content).slice(0, 300),
        });
        const bound = state.frame;
        return {
          render: (width: number) => {
            const current = context.state[stateKey] as ProbeState;
            current.resultRenders++;
            const callHiddenBeforeResult = current.frame === bound && current.resultCommitted;
            log('render-result', {
              frame: current.frame,
              width,
              resultRenders: current.resultRenders,
              callHiddenBeforeResult,
            });
            try {
              return (current.prepare ?? prepareResult)(width);
            } catch {
              return ['OMPSLOT_FALLBACK']; 
            }
          },
          invalidate: () => undefined,
        };
      },
    };
  });
}
