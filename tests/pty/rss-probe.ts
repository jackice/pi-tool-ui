import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';
import { appendFileSync } from 'node:fs';

export default function (pi: ExtensionAPI) {
  pi.on('session_start', () => {
    setTimeout(() => {
      const collect = (globalThis as { gc?: () => void }).gc;
      collect?.();
      collect?.();
      const memory = process.memoryUsage();
      const path = process.env.PI_RSS_PROBE_LOG;
      if (path) appendFileSync(path, JSON.stringify({ rss: memory.rss, heapUsed: memory.heapUsed, heapTotal: memory.heapTotal }) + '\n');
    }, 3000);
  });
}
