import { execFileSync } from 'node:child_process';
import { chmodSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';

function tmux(args: string[]): string {
  return execFileSync('tmux', args, { encoding: 'utf8', timeout: 2000 }).trim();
}

export function installReattachHook(): (() => void) | undefined {
  if (!process.env['TMUX'] || !process.env['TMUX_PANE']) return undefined;
  let session: string;
  try {
    session = tmux(['display-message', '-p', '-t', process.env['TMUX_PANE'], '#{session_id}']);
    const existing = tmux(['show-hooks', '-t', session, 'client-attached']);
    if (existing.length > 0) return undefined;
  } catch {
    return undefined;
  }
  const pidFile = join(tmpdir(), `pi-tool-ui-${process.pid}.pid`);
  const script = join(tmpdir(), `pi-tool-ui-reattach-${process.pid}.sh`);
  writeFileSync(pidFile, String(process.pid));
  writeFileSync(script, `#!/bin/sh
kill -WINCH "$(cat '${pidFile}')" 2>/dev/null
w=$(tmux display-message -p -t '${process.env['TMUX_PANE']}' '#{window_width}' 2>/dev/null)
h=$(tmux display-message -p -t '${process.env['TMUX_PANE']}' '#{window_height}' 2>/dev/null)
if [ -n "$w" ] && [ -n "$h" ]; then
  tmux resize-window -t '${session}' -x $((w + 1)) -y "$h" >/dev/null 2>&1
  tmux resize-window -t '${session}' -x "$w" -y "$h" >/dev/null 2>&1
fi
`, { mode: 0o700 });
  chmodSync(script, 0o700);
  try {
    tmux(['set-hook', '-t', session, 'client-attached', `run-shell '${script}'`]);
  } catch {
    rmSync(script, { force: true });
    rmSync(pidFile, { force: true });
    return undefined;
  }
  return () => {
    try { tmux(['set-hook', '-u', '-t', session, 'client-attached']); } catch { /* ignore */ }
    rmSync(script, { force: true });
    rmSync(pidFile, { force: true });
  };
}
