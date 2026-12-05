import type { ExtensionAPI, ToolRendererResolver, ToolRenderers } from '@earendil-works/pi-coding-agent';
import type { Component, TuiMouseEvent, TuiMouseEventResult } from '@earendil-works/pi-tui';
import { appendFileSync } from 'node:fs';

type CallContext = Parameters<NonNullable<ToolRenderers['renderCall']>>[2];
type ResultContext = Parameters<NonNullable<ToolRenderers['renderResult']>>[3];

const TOOLS = ['bash', 'read', 'write', 'edit', 'hashline', 'ask', 'ask-history', 'task', 'lsp-joint', 'dap-joint'] as const;
const stateKey = Symbol('card-layout-observer');

function counters(state: Record<PropertyKey, unknown>): Record<string, number> {
  return (state[stateKey] ??= {}) as Record<string, number>;
}

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const log = (event: string, data: object = {}) => appendFileSync(logPath, JSON.stringify({ event, ...data }) + '\n');

  // 本解析器先于 pi-tool-ui 加载，next() 返回各扩展最终合成的渲染定义。
  const resolver: ToolRendererResolver = (name, next) => {
    const resolved = next();
    if (!resolved || !(TOOLS as readonly string[]).includes(name)) return resolved;
    log('resolver-effective', {
      tool: name,
      effectiveShell: resolved.renderShell ?? 'default',
      hasCall: typeof resolved.renderCall === 'function',
      hasResult: typeof resolved.renderResult === 'function',
    });
    const wrapComponent = (component: Component, slot: 'call' | 'result',
      context: CallContext | ResultContext): Component => ({
      render(width: number) {
        const rows = component.render(width);
        const state = counters(context.state as Record<PropertyKey, unknown>);
        const key = `${slot}:${name}`;
        state[key] = (state[key] ?? 0) + 1;
        log(`render-${slot}`, {
          tool: name,
          width,
          outputPad: context.outputPad,
          expanded: context.expanded,
          isPartial: context.isPartial,
          isError: context.isError,
          rows: rows.length,
          nonEmptyRows: rows.filter((line) => line.trim().length > 0).length,
          renderIndex: state[key],
        });
        return rows;
      },
      invalidate: () => component.invalidate?.(),
      handleMouse: (event: TuiMouseEvent): TuiMouseEventResult | undefined => component.handleMouse?.(event),
    });
    const wrapCall = (original: NonNullable<ToolRenderers['renderCall']>): NonNullable<ToolRenderers['renderCall']> =>
      (args, theme, context) => {
        log('callback-call', {
          tool: name,
          outputPad: context.outputPad,
          argsComplete: context.argsComplete,
          executionStarted: context.executionStarted,
          isPartial: context.isPartial,
          expanded: context.expanded,
          isError: context.isError,
        });
        return wrapComponent(original(args, theme, context), 'call', context);
      };
    const wrapResult = (original: NonNullable<ToolRenderers['renderResult']>): NonNullable<ToolRenderers['renderResult']> =>
      (result, options, theme, context) => {
        log('callback-result', {
          tool: name,
          outputPad: context.outputPad,
          isPartial: context.isPartial,
          expanded: context.expanded,
          isError: context.isError,
        });
        return wrapComponent(original(result, options, theme, context), 'result', context);
      };
    return {
      ...resolved,
      ...(resolved.renderCall ? { renderCall: wrapCall(resolved.renderCall) } : {}),
      ...(resolved.renderResult ? { renderResult: wrapResult(resolved.renderResult) } : {}),
    };
  };
  pi.registerToolRenderer(resolver);
}
