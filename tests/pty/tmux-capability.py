#!/usr/bin/env python3
"""真实 tmux 3.8：可见/隐藏窗口/隐藏 pane、passthrough、双 client 附件。"""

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
import threading

ROOT = Path(__file__).resolve().parents[2]
SOCKET = 'pi-tool-ui-cap'


def tmux(*args):
    return subprocess.run(['tmux', '-L', SOCKET, *args], capture_output=True, text=True, check=False)


def drain_client(master):
    while True:
        try:
            if not os.read(master, 65536):
                return
        except OSError:
            return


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
        tmux('new-session', '-d', '-s', 'second', 'bash', '--noprofile', '--norc')
        time.sleep(0.5)
        main_pane = next(line.split()[0] for line in tmux('list-panes', '-t', 'main:', '-F', '#{pane_id} #{pane_active}').stdout.splitlines() if line.endswith(' 1'))
        second_pane = next(line.split()[0] for line in tmux('list-panes', '-t', 'second:', '-F', '#{pane_id} #{pane_active}').stdout.splitlines() if line.endswith(' 1'))
        hidden_window = tmux('new-window', '-d', '-P', '-F', '#{pane_id}', '-t', 'main:', 'bash', '--noprofile', '--norc').stdout.strip()
        hidden_pane = tmux('split-window', '-d', '-P', '-F', '#{pane_id}', '-t', main_pane, 'bash', '--noprofile', '--norc').stdout.strip()
        time.sleep(0.8)
        clients = []
        try:
            for session in ('main', 'second'):
                master, slave = pty.openpty()
                fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 120, 0, 0))
                process = subprocess.Popen(['tmux', '-L', SOCKET, 'attach-session', '-t', session], stdin=slave, stdout=slave,
                                           stderr=slave, env={**os.environ, 'TERM': 'xterm-256color'})
                os.close(slave)
                threading.Thread(target=drain_client, args=(master,), daemon=True).start()
                clients.append((master, process))
                time.sleep(0.7)

            def run_probe(name, target):
                out = work / f'{name}.json'
                tmux('send-keys', '-t', target, f'node {script} > {out}', 'Enter')
                return wait_file(out)

            tmux('set-option', '-g', 'allow-passthrough', 'on')
            visible = run_probe('on-visible-main', main_pane)
            visible_second = run_probe('on-visible-second', second_pane)
            hidden_window_probe = run_probe('hidden-window', hidden_window) if hidden_window else None
            hidden_pane_probe = run_probe('hidden-pane', hidden_pane) if hidden_pane else None

            tmux('set-option', '-g', 'allow-passthrough', 'off')
            off = run_probe('off-visible-main', main_pane)

            client_list = tmux('list-clients', '-F', '#{client_tty} #{client_flags} #{client_session}').stdout.strip().splitlines()
            report = {
                'pi_version': subprocess.run(['pi', '--version'], capture_output=True, text=True, check=True).stdout.strip(),
                'tmux': tmux('-V').stdout.strip(),
                'clients': client_list,
                'on_visible_main': visible,
                'on_visible_second': visible_second,
                'hidden_window': hidden_window_probe,
                'hidden_pane': hidden_pane_probe,
                'off_visible_main': off,
            }
            assert visible['visible'] is True and visible.get('attachment'), report
            assert visible_second['visible'] is True and visible_second.get('attachment'), report
            assert visible['attachment'] != visible_second['attachment'], report
            if hidden_window_probe is not None:
                assert hidden_window_probe['visible'] is False, report
            if hidden_pane_probe is not None:
                assert hidden_pane_probe['visible'] is False, report
            assert off['visible'] is False, report
            out = ROOT / 'docs/evidence/g2-tmux-capability.json'
            out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
            print(json.dumps(report, ensure_ascii=False, indent=2))
        finally:
            for master, process in clients:
                process.kill(); process.wait(timeout=3); os.close(master)
            tmux('kill-server')


if __name__ == '__main__':
    main()
