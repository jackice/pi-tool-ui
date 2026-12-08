from evidence_meta import annotate
#!/usr/bin/env python3
"""手动刷新：/tool-ui-images-refresh 后定向删除并重新上传。"""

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


def read_until(master, output, needle, timeout=30):
    deadline = time.monotonic() + timeout
    while output.find(needle) < 0:
        if time.monotonic() > deadline:
            raise AssertionError((needle, bytes(output[-1000:]).decode(errors='replace')))
        if select.select([master], [], [], 0.2)[0]:
            output.extend(os.read(master, 65536))


def drain(master, output, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if select.select([master], [], [], 0.1)[0]:
            output.extend(os.read(master, 65536))


def main():
    pi = shutil.which('pi'); assert pi
    with tempfile.TemporaryDirectory(prefix='pi-p2-refresh-') as directory:
        work = Path(directory); agent = work / 'agent'; agent.mkdir()
        (agent / 'settings.json').write_text(json.dumps({
            'terminal': {'showImages': True, 'images': 'auto'},
            'toolUi': {'enabled': True, 'tools': {'read': {'enabled': True, 'layout': 'legacy'}},
                       'images': {'enabled': True, 'maxWidthCells': 60, 'maxHeightCells': 20}},
        }))
        (work / 'fixture.png').write_bytes(png_fixture(padding=7000))
        env = {'PATH': os.environ['PATH'], 'HOME': str(work), 'TERM': 'tmux-256color',
               'TMUX': str(work / 'unused.sock') + ',1,0', 'PI_HYPERLINKS': '0', 'PI_TELEMETRY': '0',
               'PI_TMUX_IMAGE_FORCE_VISIBLE': '1', 'PI_A07_IMAGE': 'fixture.png'}
        command = [pi, '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp',
                   '--no-skills', '--no-prompt-templates', '--no-context-files', '--no-session',
                   '-e', str(ROOT / 'dist/index.js'), '-e', str(ROOT / 'tests/pty/a07-image-provider.ts'),
                   '--model', 'a07-image/local', '--tools', 'read', '--tui-mode', 'regular', 'Read the local fixture']
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 0, 0))
        process = subprocess.Popen(command, env=env, cwd=work, stdin=slave, stdout=slave, stderr=slave)
        os.close(slave); output = bytearray()
        try:
            read_until(master, output, b'A07_PI_DONE'); os.write(master, b'\x0f'); drain(master, output, 1.2)
            before = bytes(output); before_dcs = before.count(b'\x1bPtmux;'); before_cells = before.count(PLACEHOLDER)
            os.write(master, b'\x0f'); drain(master, output, 0.5)
            os.write(master, b'/refresh-images'); time.sleep(0.3); os.write(master, b'\r'); drain(master, output, 1.0)
            os.write(master, b'\x0f'); drain(master, output, 2.5)
            after = bytes(output); Path('/tmp/p2-refresh.raw').write_bytes(after); after_dcs = after.count(b'\x1bPtmux;'); after_cells = after.count(PLACEHOLDER)
            report = {'pi_version': subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip(),
                      'before_dcs': before_dcs, 'before_placeholders': before_cells,
                      'after_dcs': after_dcs, 'after_placeholders': after_cells,
                      'delta_dcs': after_dcs - before_dcs, 'delta_placeholders': after_cells - before_cells}
            assert before_dcs > 0 and before_cells > 0, report
            assert after_dcs - before_dcs == 5, report
            assert after_cells - before_cells == 2, report
            out = ROOT / 'docs/evidence/g2-refresh.json'; out.write_text(json.dumps(annotate(report, []), ensure_ascii=False, indent=2) + '\n')
            print(json.dumps(annotate(report, []), ensure_ascii=False, indent=2))
        finally:
            if process.poll() is None: process.kill()
            process.wait(timeout=3); os.close(master)


if __name__ == '__main__':
    main()
