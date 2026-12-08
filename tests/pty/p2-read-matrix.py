from evidence_meta import annotate
#!/usr/bin/env python3
"""G2 read 配置矩阵：图片开关、showImages、native protocol。"""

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
            raise AssertionError((needle, bytes(output[-2000:]).decode(errors='replace')))
        if select.select([master], [], [], 0.2)[0]:
            output.extend(os.read(master, 65536))


def run_case(pi, work, name, settings, extra_env=None):
    agent = work / name
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps(settings))
    env = {
        'PATH': os.environ['PATH'], 'HOME': str(work), 'TERM': 'tmux-256color',
        'TMUX': str(work / 'unused.sock') + ',1,0',
        'PI_HYPERLINKS': '0', 'PI_TELEMETRY': '0', 'PI_TMUX_IMAGE_FORCE_VISIBLE': '1',
        'PI_A07_IMAGE': 'fixture.png',
    }
    env.update(extra_env or {})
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
        read_until(master, output, b'A07_PI_DONE')
        os.write(master, b'\x0f')
        deadline = time.monotonic() + 1.2
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                output.extend(os.read(master, 65536))
        text = bytes(output)
        return {'name': name, 'dcs': text.count(b'\x1bPtmux;'), 'placeholders': text.count(PLACEHOLDER), 'done': b'A07_PI_DONE' in text}
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=3)
        os.close(master)


def main():
    pi = shutil.which('pi')
    assert pi
    base = {
        'terminal': {'showImages': True, 'images': 'auto'},
        'toolUi': {'enabled': True, 'tools': {'read': {'enabled': True, 'layout': 'legacy'}},
                   'images': {'enabled': True, 'maxWidthCells': 60, 'maxHeightCells': 20}},
    }
    cases = []
    with tempfile.TemporaryDirectory(prefix='pi-g2-matrix-') as directory:
        work = Path(directory)
        (work / 'fixture.png').write_bytes(png_fixture(padding=7000))
        cases.append(run_case(pi, work, 'on', base))
        off = json.loads(json.dumps(base)); off['toolUi']['images']['enabled'] = False
        cases.append(run_case(pi, work, 'images-off', off))
        hidden = json.loads(json.dumps(base)); hidden['terminal']['showImages'] = False
        cases.append(run_case(pi, work, 'show-images-off', hidden))
        settings_off = json.loads(json.dumps(base)); settings_off['terminal']['images'] = False
        cases.append(run_case(pi, work, 'settings-images-off', settings_off))
        settings_kitty = json.loads(json.dumps(base)); settings_kitty['terminal']['images'] = 'kitty'
        cases.append(run_case(pi, work, 'settings-kitty', settings_kitty))
        settings_iterm2 = json.loads(json.dumps(base)); settings_iterm2['terminal']['images'] = 'iterm2'
        cases.append(run_case(pi, work, 'settings-iterm2', settings_iterm2))
        cases.append(run_case(pi, work, 'no-tmux', base, {'TMUX': ''}))
        cases.append(run_case(pi, work, 'native-kitty', base, {'PI_IMAGE_PROTOCOL': 'kitty'}))
        cases.append(run_case(pi, work, 'native-none', base, {'PI_IMAGE_PROTOCOL': 'none'}))
    expectations = {'on': (4, 2), 'images-off': (0, 0), 'show-images-off': (0, 0), 'settings-images-off': (0, 0),
                    'settings-kitty': (0, 0), 'settings-iterm2': (0, 0), 'no-tmux': (0, 0),
                    'native-kitty': (0, 0), 'native-none': (0, 0)}
    for case in cases:
        assert case['done'], case
        assert (case['dcs'], case['placeholders']) == expectations[case['name']], case
    report = {'pi_version': subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip(), 'cases': cases}
    out = ROOT / 'docs/evidence/g2-read-matrix.json'
    out.write_text(json.dumps(annotate(report, []), ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(annotate(report, []), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
