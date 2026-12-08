from evidence_meta import annotate
#!/usr/bin/env python3
"""P2 真实 read + pi-ui image host 集成探针（PTY，模拟 tmux 能力）。"""

import json
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess
import tempfile
import termios
import time
import fcntl

from tmux_image_fixture import png_fixture

ROOT = Path(__file__).resolve().parents[2]
PLACEHOLDER = chr(0x10eeee).encode()


def read_until(master, output, needle, timeout=20):
    deadline = time.monotonic() + timeout
    while output.find(needle) < 0:
        if time.monotonic() > deadline:
            raise AssertionError((needle, bytes(output[-2000:]).decode(errors='replace')))
        if select.select([master], [], [], 0.2)[0]:
            output.extend(os.read(master, 65536))


def main():
    pi = shutil.which('pi')
    assert pi
    with tempfile.TemporaryDirectory(prefix='pi-p2-read-') as directory:
        work = Path(directory)
        agent = work / 'agent'
        agent.mkdir()
        (agent / 'settings.json').write_text(json.dumps({
            'terminal': {'showImages': True, 'images': 'auto'},
            'toolUi': {
                'enabled': True,
                'tools': {'read': {'enabled': True, 'layout': 'legacy'}},
                'images': {'enabled': True, 'maxWidthCells': 60, 'maxHeightCells': 20},
            },
        }))
        image = png_fixture(padding=7000)
        (work / 'fixture.png').write_bytes(image)
        env = {
            'PATH': os.environ['PATH'], 'HOME': str(work), 'TERM': 'tmux-256color',
            'TMUX': str(work / 'unused.sock') + ',1,0',
            'PI_HYPERLINKS': '0', 'PI_TELEMETRY': '0', 'PI_TMUX_IMAGE_FORCE_VISIBLE': '1',
            'PI_A07_IMAGE': 'fixture.png',
        }
        command = [
            pi, '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp',
            '--no-skills', '--no-prompt-templates', '--no-context-files', '--no-session',
            '-e', str(ROOT / 'dist/index.js'), '-e', str(ROOT / 'tests/pty/a07-image-provider.ts'),
            '--model', 'a07-image/local', '--tools', 'read', '--tui-mode', 'regular', 'Read the local fixture',
        ]
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 0, 0))
        process = subprocess.Popen(command, env=env, cwd=work, stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        output = bytearray()
        try:
            read_until(master, output, b'A07_PI_DONE', timeout=30)
            start = len(output)
            os.write(master, b'\x0f')
            read_until(master, output, PLACEHOLDER, timeout=20)
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline:
                if select.select([master], [], [], 0.1)[0]:
                    output.extend(os.read(master, 65536))
            text = bytes(output)
            report = {
                'pi_version': subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip(),
                'host': '官方 Pi + pi-tool-ui dist + pi-ui image (PTY simulated tmux)',
                'tmux_dcs': text.count(b'\x1bPtmux;'),
                'placeholders': text.count(PLACEHOLDER),
                'marker': b'A07_PI_DONE' in text,
            }
            assert report['tmux_dcs'] == 4, report
            assert report['placeholders'] == 2, report
            out = ROOT / 'docs/evidence/p2-read-image.json'
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(annotate(report, []), ensure_ascii=False, indent=2) + '\n')
            print(json.dumps(annotate(report, []), ensure_ascii=False, indent=2))
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=3)
            os.close(master)


if __name__ == '__main__':
    main()
