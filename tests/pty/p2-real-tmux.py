from evidence_meta import annotate
#!/usr/bin/env python3
"""真实 tmux 3.8 + attached client：read 图片外层裸 APC 证据。"""

import json
import os
from pathlib import Path
import pty
import select
import shlex
import shutil
import struct
import subprocess
import tempfile
import termios
import threading
import time
import fcntl

from tmux_image_fixture import png_fixture

ROOT = Path(__file__).resolve().parents[2]
SOCKET = 'pi-p2-real-tmux'
PLACEHOLDER = chr(0x10eeee).encode()


def tmux(*args):
    return subprocess.run(['tmux', '-L', SOCKET, *args], capture_output=True, text=True)


def main():
    pi = shutil.which('pi'); assert pi
    tmux('kill-server')
    with tempfile.TemporaryDirectory(prefix='pi-p2-real-') as directory:
        work = Path(directory); agent = work / 'agent'; agent.mkdir()
        (agent / 'settings.json').write_text(json.dumps({
            'terminal': {'showImages': True, 'images': 'auto'},
            'toolUi': {'enabled': True, 'tools': {'read': {'enabled': True, 'layout': 'legacy'}},
                       'images': {'enabled': True, 'maxWidthCells': 60, 'maxHeightCells': 20}},
        }))
        (work / 'fixture.png').write_bytes(png_fixture(padding=7000))
        tmux('new-session', '-d', '-s', 'main', 'bash', '--noprofile', '--norc')
        time.sleep(0.5)
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 100 * 17, 76 * 44))
        client = subprocess.Popen(['tmux', '-L', SOCKET, 'attach-session', '-t', 'main'], stdin=slave, stdout=slave,
                                  stderr=slave, env={**os.environ, 'TERM': 'xterm-256color'})
        os.close(slave)
        captured = bytearray(); stop = threading.Event()
        def reader():
            while not stop.is_set():
                if select.select([master], [], [], 0.1)[0]:
                    try:
                        data = os.read(master, 65536)
                    except OSError:
                        return
                    if not data:
                        return
                    captured.extend(data)
        threading.Thread(target=reader, daemon=True).start()
        try:
            time.sleep(1.0)
            pane = tmux('list-panes', '-t', 'main:', '-F', '#{pane_id}').stdout.splitlines()[0]
            command = 'cd ' + shlex.quote(str(work)) + ' && ' + shlex.join([
                'env', 'TERM_PROGRAM=ghostty', 'PI_HYPERLINKS=0', 'PI_TELEMETRY=0', 'PI_A07_IMAGE=fixture.png', pi,
                '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp', '--no-skills',
                '--no-prompt-templates', '--no-context-files', '--no-session',
                '-e', str(ROOT / 'dist/index.js'), '-e', str(ROOT / 'tests/pty/a07-image-provider.ts'),
                '--model', 'a07-image/local', '--tools', 'read', '--tui-mode', 'regular', 'Read the local fixture',
            ])
            tmux('set-option', '-g', 'allow-passthrough', 'on')
            tmux('send-keys', '-t', pane, command, 'Enter')
            deadline = time.monotonic() + 30
            while captured.find(b'A07_PI_DONE') < 0:
                if time.monotonic() > deadline:
                    raise AssertionError(bytes(captured[-2000:]).decode(errors='replace'))
                time.sleep(0.2)
            tmux('send-keys', '-t', pane, 'C-o')
            deadline = time.monotonic() + 20
            while captured.find(PLACEHOLDER) < 0:
                if time.monotonic() > deadline:
                    raise AssertionError(bytes(captured[-2000:]).decode(errors='replace'))
                time.sleep(0.2)
            text = bytes(captured)
            report = {
                'pi_version': subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip(),
                'tmux': tmux('-V').stdout.strip(),
                'tmux_dcs': text.count(b'\x1bPtmux;'),
                'bare_apc': text.count(b'\x1b_G'),
                'uploads': text.count(b'\x1b_Ga=t'),
                'placements': text.count(b'\x1b_Ga=p'),
                'placeholders': text.count(PLACEHOLDER),
                'marker': b'A07_PI_DONE' in text,
                'client_cell': tmux('display-message', '-p', '#{client_cell_width}x#{client_cell_height}').stdout.strip(),
            }
            assert report['bare_apc'] > 0, report
            assert report['uploads'] > 0, report
            assert report['placements'] > 0, report
            assert report['placeholders'] > 0, report
            out = ROOT / 'docs/evidence/p2-read-real-tmux.json'
            out.write_text(json.dumps(annotate(report, ['real nested tmux server', 'full visual matrix']), ensure_ascii=False, indent=2) + '\n')
            print(json.dumps(annotate(report, ['real nested tmux server', 'full visual matrix']), ensure_ascii=False, indent=2))
        finally:
            stop.set(); client.kill(); client.wait(timeout=3); os.close(master); tmux('kill-server')


if __name__ == '__main__':
    main()
