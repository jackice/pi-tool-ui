#!/usr/bin/env python3
"""真实 nested tmux：外层 tmux pane 内启动内层 tmux client，验证 probe fail-closed。"""

import json, os, pty, select, shutil, struct, subprocess, tempfile, termios, threading, time, fcntl
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUTER = 'pi-nested-outer'; INNER = 'pi-nested-inner'

def tm(sock, *args):
    return subprocess.run(['tmux', '-L', sock, *args], capture_output=True, text=True)

def main():
    assert shutil.which('tmux')
    tm(OUTER, 'kill-server'); tm(INNER, 'kill-server')
    with tempfile.TemporaryDirectory(prefix='pi-nested-') as d:
        work = Path(d); probe = work/'probe.mjs'; out = work/'result.json'
        probe.write_text("import { createDefaultTerminalProbe } from " + json.dumps(str(ROOT/'dist/integration/image-host.js')) + ";\n"
                         "const p=createDefaultTerminalProbe(); console.log(JSON.stringify(await p.checkAsync()));\n")
        tm(OUTER, 'new-session', '-d', '-s', 'outer', 'bash', '--noprofile', '--norc'); time.sleep(.4)
        tm(INNER, 'new-session', '-d', '-s', 'inner', 'bash', '--noprofile', '--norc')
        tm(INNER, 'set-option', '-g', 'allow-passthrough', 'on')
        master, slave = pty.openpty(); fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 2040, 1760))
        client = subprocess.Popen(['tmux', '-L', OUTER, 'attach-session', '-t', 'outer'], stdin=slave, stdout=slave, stderr=slave,
                                  env={**os.environ, 'TERM': 'xterm-256color'})
        os.close(slave); stop = threading.Event()
        def drain():
            while not stop.is_set():
                try: ready = select.select([master], [], [], .1)[0]
                except OSError: return
                if ready:
                    try: data = os.read(master, 65536)
                    except OSError: return
                    if not data: return
        threading.Thread(target=drain, daemon=True).start()
        try:
            time.sleep(1.0)
            outer_pane = tm(OUTER, 'list-panes', '-t', 'outer:', '-F', '#{pane_id}').stdout.splitlines()[0]
            # 在外层 pane 内 attach 内层 tmux client。
            tm(OUTER, 'send-keys', '-t', outer_pane, f'tmux -L {INNER} attach-session -t inner', 'Enter')
            time.sleep(1.0)
            inner_pane = tm(INNER, 'list-panes', '-t', 'inner:', '-F', '#{pane_id}').stdout.splitlines()[0]
            client_term = tm(INNER, 'display-message', '-p', '-t', inner_pane, '#{client_termname}').stdout.strip()
            attached = tm(INNER, 'display-message', '-p', '-t', inner_pane, '#{session_attached}').stdout.strip()
            tm(INNER, 'send-keys', '-t', inner_pane, f'TERM_PROGRAM=ghostty node {probe} > {out}', 'Enter')
            deadline = time.monotonic() + 10
            while not (out.exists() and out.stat().st_size):
                if time.monotonic() > deadline: raise AssertionError('probe timeout')
                time.sleep(.1)
            result = json.loads(out.read_text())
            report = {'outer_tmux': tm(OUTER, '-V').stdout.strip(), 'inner_tmux': tm(INNER, '-V').stdout.strip(),
                      'client_termname': client_term, 'session_attached': attached, 'probe': result}
            assert attached == '1', report
            assert client_term.startswith('screen') or client_term.startswith('tmux'), report
            assert result.get('visible') is False, report
            (ROOT/'docs/evidence/g3-nested-tmux.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
            print(json.dumps(report, ensure_ascii=False, indent=2))
        finally:
            stop.set()
            if client.poll() is None: client.kill(); client.wait(timeout=3)
            os.close(master); tm(INNER, 'kill-server'); tm(OUTER, 'kill-server')

if __name__ == '__main__': main()
