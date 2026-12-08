import { appendFileSync } from 'node:fs';
import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';

export default function (pi: ExtensionAPI): void {
  const logPath = process.env['I05_LOG'];
  const log = (event: Record<string, unknown>) => {
    if (logPath) appendFileSync(logPath, JSON.stringify(event) + '\n');
  };
  pi.on('session_start', (event, ctx) => {
    log({ event: 'session_start', reason: event.reason, file: ctx.sessionManager.getSessionFile() });
  });
  pi.on('session_shutdown', (event) => log({ event: 'session_shutdown', reason: event.reason }));
  pi.on('session_tree', (event) => log({ event: 'session_tree', targetId: (event as { targetId?: string }).targetId }));
  pi.registerCommand('i05-switch', {
    description: 'Switch session for lifecycle test',
    async handler(args, ctx) {
      const target = args.trim();
      log({ event: 'switch_request', target });
      await ctx.switchSession(target, { withSession: async () => log({ event: 'switch_with_session', target }) });
    },
  });
  pi.registerCommand('i05-tree', {
    description: 'Navigate tree for lifecycle test',
    async handler(args, ctx) {
      const target = args.trim();
      log({ event: 'tree_request', target });
      await ctx.navigateTree(target);
    },
  });
  pi.registerCommand('i05-entries', {
    description: 'Log session entries',
    async handler(_args, ctx) {
      log({ event: 'entries', entries: ctx.sessionManager.getEntries().map((entry) => ({ id: entry.id, type: entry.type })) });
    },
  });
}
