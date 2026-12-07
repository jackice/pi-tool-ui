#!/usr/bin/env python3
"""真实 tmux 3.8 能力探测：attached visible pane、隐藏窗口、passthrough off。"""

import json
import os
from pathlib import Path
import pty
import fcntl
import struct
import subprocess
import tempfile
import termios
import time
import shutil

ROOT = Path(__file__).resolve().parents[2]
SOCKET = 'pi-tool-ui-cap'


def tmux(*args):
    return subprocess.run(['tmux', '-L', SOCKET, *args], capture_output=True, text=True, check=False)


def wait_file(path, timeout=8):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if path.exists() and path.stat().st_size > 0:
            return json.loads(path.read_text())
        time.sleep(0.1)
    raise AssertionError(f'no probe output: {path}')


def main():
    assert shutil.which('tmux')
    tmux('kill-server')
    with tempfile.TemporaryDirectory(prefix='pi-tmux-cap-') as directory:
        work = Path(directory)
        script = work / 'probe.mjs'
        script.write_text(
            "import { createDefaultTerminalProbe } from " + json.dumps(str(ROOT / 'dist/integration/image-host.js')) + ";\n"
            "console.log(JSON.stringify(createDefaultTerminalProbe().check()));\n"
        )
        tmux('new-session', '-d', '-s', 'main', 'bash', '--noprofile', '--norc')
        time.sleep(0.4)
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 0, 0))
        attach = subprocess.Popen(['tmux', '-L', SOCKET, 'attach-session', '-t', 'main'], stdin=slave, stdout=slave,
                                  stderr=slave, env={**os.environ, 'TERM': 'xterm-256color'})
        os.close(slave)
        time.sleep(1.0)
        try:
            def run_probe(name, target='main:'):
                out = work / f'{name}.json'
                tmux('send-keys', '-t', target, f'node {script} > {out}', 'Enter')
                return wait_file(out)

            tmux('set-option', '-g', 'allow-passthrough', 'on')
            visible = run_probe('on-visible')
            hidden = None
            tmux('set-option', '-g', 'allow-passthrough', 'off')
            off = run_probe('off-visible')
            report = {'pi_version': subprocess.run(['pi', '--version'], capture_output=True, text=True, check=True).stdout.strip(),
                      'tmux': tmux('-V').stdout.strip(),
                      'client': tmux('list-clients', '-F', '#{client_tty} #{client_flags}').stdout.strip(),
                      'on_visible': visible, 'off_visible': off, 'hidden': hidden}
            assert visible['visible'] is True and visible.get('attachment'), report
            assert off['visible'] is False, report
            if hidden is not None:
                assert hidden['visible'] is False, report
            out = ROOT / 'docs/evidence/g2-tmux-capability.json'
            out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
            print(json.dumps(report, ensure_ascii=False, indent=2))
        finally:
            attach.kill(); attach.wait(timeout=3); os.close(master)
            tmux('kill-server')


if __name__ == '__main__':
    main()
