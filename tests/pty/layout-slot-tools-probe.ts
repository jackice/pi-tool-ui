import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { fauxProvider, fauxAssistantMessage, fauxToolCall } from '@earendil-works/pi-ai';
import { appendFileSync } from 'node:fs';

const stateKey = Symbol('layout-slot-tools-probe');
const tool = process.env.PI_SLOT_TOOL ?? 'read';
let frame = 0;

interface ProbeState {
  frame: number;
  resultCommitted: boolean;
  callRenders: number;
  resultRenders: number;
}

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const log = (event: string, data: object = {}) => appendFileSync(logPath, JSON.stringify({ event, ...data }) + '\n');
  const faux = fauxProvider({ provider: 'tool-ui-layout-tools', models: [{ id: 'local' }] });
  faux.setResponses([
    fauxAssistantMessage(
      tool === 'read'
        ? fauxToolCall('read', { path: 'fixture.txt' }, { id: 'layout-slot-read' })
        : tool === 'write'
          ? fauxToolCall('write', { path: 'written.txt', content: 'hello\nworld\n' }, { id: 'layout-slot-write' })
          : fauxToolCall('edit', { path: 'notes.txt', oldText: 'beta', newText: 'beta2' }, { id: 'layout-slot-edit' }),
      { stopReason: 'toolUse' },
    ),
    fauxAssistantMessage('LAYOUT_TOOLS_DONE'),
  ]);
  pi.registerProvider(faux.provider);

  pi.registerToolRenderer((name, next) => {
    const original = next();
    if (name !== tool || !original) return original;
    return {
      ...original,
      renderShell: 'self',
      renderCall(args, _theme, context) {
        const state = (context.state[stateKey] ??= {
          frame: ++frame,
          resultCommitted: false,
          callRenders: 0,
          resultRenders: 0,
        }) as ProbeState;
        if (state.resultCommitted) {
          state.frame = ++frame;
          state.resultCommitted = false;
        }
        log('callback-call', {
          frame: state.frame,
          argsComplete: context.argsComplete,
          executionStarted: context.executionStarted,
          isPartial: context.isPartial,
          expanded: context.expanded,
          outputPad: context.outputPad,
          args: JSON.stringify(args).slice(0, 200),
        });
        const bound = state.frame;
        return {
          render: (width: number) => {
            const current = context.state[stateKey] as ProbeState;
            const hidden = current.frame === bound && current.resultCommitted;
            current.callRenders++;
            log('render-call', { frame: current.frame, width, hidden, callRenders: current.callRenders });
            return hidden ? [] : [`TOOLSLOT_CALL ${width}`];
          },
          invalidate: () => undefined,
        };
      },
      renderResult(result, options, _theme, context) {
        const state = (context.state[stateKey] ??= {
          frame: ++frame,
          resultCommitted: false,
          callRenders: 0,
          resultRenders: 0,
        }) as ProbeState;
        state.resultCommitted = true;
        const bound = state.frame;
        log('callback-result', {
          frame: bound,
          isPartial: options.isPartial,
          isError: context.isError,
          durationMs: context.durationMs,
          content: JSON.stringify(result.content).slice(0, 300),
        });
        return {
          render: (width: number) => {
            const current = context.state[stateKey] as ProbeState;
            current.resultRenders++;
            log('render-result', {
              frame: current.frame,
              width,
              resultRenders: current.resultRenders,
              callHiddenBeforeResult: current.frame === bound && current.resultCommitted,
            });
            return [`TOOLSLOT_RESULT ${tool} ${width}`];
          },
          invalidate: () => undefined,
        };
      },
    };
  });
}
