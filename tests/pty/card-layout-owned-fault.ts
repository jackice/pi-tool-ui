import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { createRequire } from 'node:module';
import { appendFileSync } from 'node:fs';

const requireLocal = createRequire(import.meta.url);

export default function (pi: ExtensionAPI) {
  const logPath = process.env.PI_TOOL_UI_PROBE_LOG;
  if (!logPath) throw new Error('PI_TOOL_UI_PROBE_LOG is required');
  const log = (event: string, data: object = {}) => appendFileSync(logPath, JSON.stringify({ event, ...data }) + '\n');
  const target = process.env.PI_CARD_LAYOUT_OWNED_FAULT;
  if (target !== 'read' && target !== 'write' && target !== 'bash' && target !== 'hashline') return;
  const module = requireLocal(target === 'hashline' ? '@jackice/pi-ui/views/edit' : target === 'bash' ? '@jackice/pi-ui/views/bash' : `@jackice/pi-ui/views/${target}`) as Record<string, unknown>;
  const exportName = target === 'read' ? 'ReadView' : target === 'write' ? 'WriteView' : target === 'bash' ? 'BashView' : 'EditView';
  const view = module[exportName] as { prototype: { render: (...args: unknown[]) => unknown } };
  view.prototype.render = () => {
    throw new Error(`faulted owned ${target} view`);
  };
  log('owned-fault-applied', { target });
}
