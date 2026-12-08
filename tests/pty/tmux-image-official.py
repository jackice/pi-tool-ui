#!/usr/bin/env python3
"""G0-A 官方 Pi 包图片通道最小探针。

仅通过公开扩展 API 加载 provider；PTY 里设置 TMUX 以走 Pi 的 tmux 能力分支，
捕获 Pi 进程实际写出的字节。不启动 tmux server，也不验证外层终端像素。
"""

import argparse
import base64
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import struct
import subprocess
import tempfile
import termios
import time

from tmux_image_fixture import png_fixture

DONE = b'TMUX_IMAGE_OFFICIAL_DONE'
SUMMARY = b'IMAGE_PROBE_SUMMARY'
PLACEHOLDER = chr(0x10eeee).encode()
DCS = re.compile(rb'\x1bPtmux;((?:\x1b\x1b|[^\x1b])*?)\x1b\\')
APC = re.compile(rb'\x1b_G([^;\x1b]*)(?:;([^\x1b]*))?\x1b\\')
BARE_APC = re.compile(rb'(?<!\x1b)\x1b_G([^;\x1b]*)(?:;([^\x1b]*))?\x1b\\')
BARE_UPLOAD = re.compile(rb'(?<!\x1b)\x1b_Ga=[tT],')


class Capture:
    def __init__(self, raw, events, base64_data, image_id):
        self.raw = raw
        self.events = events
        self.base64_data = base64_data
        self.image_id = image_id
        self.commands = []
        open_upload = False
        for match in DCS.finditer(raw):
            inner = match.group(1).replace(b'\x1b\x1b', b'\x1b')
            for apc in APC.finditer(inner):
                params = dict(item.split(b'=', 1) for item in apc.group(1).split(b',') if b'=' in item)
                action = params.get(b'a', b'')
                if action == b't':
                    open_upload = True
                    transfer = 'upload'
                elif b'm' in params and open_upload:
                    transfer = 'upload'
                else:
                    transfer = action.decode(errors='replace')
                    open_upload = False
                if params.get(b'm') == b'0':
                    open_upload = False
                self.commands.append({
                    'index': match.start() + apc.start(),
                    'action': action.decode(errors='replace'),
                    'transfer': transfer,
                    'params': {key.decode(): value.decode(errors='replace') for key, value in params.items()},
                    'payload': apc.group(2) or b'',
                })
        self.bare_commands = []
        open_upload = False
        for match in BARE_APC.finditer(raw):
            params = dict(item.split(b'=', 1) for item in match.group(1).split(b',') if b'=' in item)
            action = params.get(b'a', b'')
            if action == b't':
                open_upload = True
                transfer = 'upload'
            elif b'm' in params and open_upload:
                transfer = 'upload'
            else:
                transfer = action.decode(errors='replace')
                open_upload = False
            if params.get(b'm') == b'0':
                open_upload = False
            self.bare_commands.append({
                'index': match.start(),
                'action': action.decode(errors='replace'),
                'transfer': transfer,
                'params': {key.decode(): value.decode(errors='replace') for key, value in params.items()},
                'payload': match.group(2) or b'',
            })

    def actions(self, name):
        return [command for command in self.commands if command['transfer'] == name]

    def uploads(self):
        return self.actions('upload')

    def bare_actions(self, name):
        return [command for command in self.bare_commands if command['transfer'] == name]

    def upload_payload(self):
        return b''.join(command['payload'] for command in self.uploads())

    def placeholder_count(self):
        return self.raw.count(PLACEHOLDER)

    def summary(self):
        return {
            'dcs_commands': len(self.commands),
            'uploads': len(self.uploads()),
            'placements': len(self.actions('p')),
            'deletes': len(self.actions('d')),
            'placeholder_cells': self.placeholder_count(),
            'bare_native_uploads': len(BARE_UPLOAD.findall(self.raw)),
            'bare_uploads': len(self.bare_actions('upload')),
            'bare_placements': len(self.bare_actions('p')),
            'bare_deletes': len(self.bare_actions('d')),
            'events': self.events,
        }


def read_until(master, output, needle, timeout=12, start=0):
    deadline = time.monotonic() + timeout
    while output.find(needle, start) < 0:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError((needle, bytes(output[-4000:]).decode(errors='replace')))
        if not select.select([master], [], [], min(remaining, 0.2))[0]:
            continue
        try:
            data = os.read(master, 65536)
        except OSError as error:
            if error.errno == errno.EIO:
                break
            raise
        if not data:
            break
        output.extend(data)
    assert output.find(needle, start) >= 0, (needle, bytes(output[-4000:]).decode(errors='replace'))
    return output.index(needle, start)


def drain(master, output, seconds=0.6):
    deadline = time.monotonic() + seconds
    while (remaining := deadline - time.monotonic()) > 0:
        if not select.select([master], [], [], remaining)[0]:
            break
        try:
            data = os.read(master, 65536)
        except OSError as error:
            if error.errno == errno.EIO:
                break
            raise
        if not data:
            break
        output.extend(data)


def validate(capture, base64_data, image_id, expect_upload):
    uploads = capture.uploads()
    placements = capture.actions('p')
    deletes = capture.actions('d')
    if not expect_upload:
        assert not uploads, capture.summary()
        assert not placements, capture.summary()
        assert not deletes, capture.summary()
        assert capture.placeholder_count() == 0, capture.summary()
        return
    assert uploads, capture.summary()
    first = uploads[0]
    assert first['params'].get('i') == str(image_id) and first['params'].get('f') == '100', first
    assert first['params'].get('q') == '2', first
    if len(uploads) > 1:
        assert first['params'].get('m') == '1', uploads
        for middle in uploads[1:-1]:
            assert middle['params'].get('m') == '1' and middle['params'].get('q') == '2', uploads
        assert uploads[-1]['params'].get('m') == '0', uploads
        assert uploads[-1]['params'].get('q') == '2', uploads
    else:
        assert 'm' not in first['params'], uploads
    assert all(len(command['payload']) <= 4096 for command in uploads), capture.summary()
    assert all(len(command['payload']) == 4096 for command in uploads[:-1]), capture.summary()
    assert capture.upload_payload() == base64_data.encode('ascii'), (
        len(capture.upload_payload()), len(base64_data), 'upload payload mismatch')
    assert len(placements) >= 1, capture.summary()
    placement = placements[0]
    assert placement['params'].get('i') == str(image_id), placement
    assert placement['params'].get('U') == '1' and placement['params'].get('q') == '2', placement
    columns = int(placement['params']['c'])
    rows = int(placement['params']['r'])
    assert uploads[-1]['index'] < placement['index'], capture.summary()
    first_cell = capture.raw.find(PLACEHOLDER)
    assert placement['index'] < first_cell, capture.summary()
    assert capture.placeholder_count() == columns * rows, (capture.placeholder_count(), columns, rows)
    assert not deletes, capture.summary()


def validate_final(capture, initial, image_id, expect_delete):
    assert len(capture.uploads()) == len(initial.uploads()), (capture.summary(), initial.summary())
    assert len(capture.actions('p')) >= len(initial.actions('p')), (capture.summary(), initial.summary())
    deletes = capture.actions('d')
    if expect_delete:
        assert deletes, capture.summary()
        deletion = deletes[-1]
        assert deletion['params'].get('d') == 'I' and deletion['params'].get('i') == str(image_id), deletion
        assert deletion['params'].get('q') == '2', deletion
        assert deletion['index'] > initial.actions('p')[0]['index'], capture.summary()
    else:
        assert not deletes, capture.summary()


def run_case(pi, provider, run_root, mode, name, settings, expand, collapse=False, reopen=False, exit_after=False, redraw=0, resize=False, protocol=None, image_id=66051):
    work = run_root / f'{mode}-{name}'
    agent = work / 'agent'
    agent.mkdir(parents=True)
    (agent / 'settings.json').write_text(json.dumps({'terminal': settings}))
    fixture = png_fixture(padding=7000)
    (work / 'fixture.png').write_bytes(fixture)
    base64_data = base64.b64encode(fixture).decode('ascii')
    log = work / 'events.jsonl'
    env = {
        'PATH': os.environ['PATH'],
        'HOME': str(work),
        'TERM': 'tmux-256color',
        'TMUX': str(work / 'unused.sock') + ',1,0',
        'PI_HYPERLINKS': '0',
        'PI_TELEMETRY': '0',
        'PI_TMUX_IMAGE_PROBE_LOG': str(log),
        'PI_TMUX_IMAGE_PROBE_IMAGE': 'fixture.png',
        'PI_TMUX_IMAGE_PROBE_ID': str(image_id),
        'PI_IMAGE_EXIT_PATH': os.environ.get('PI_IMAGE_EXIT_PATH', ''),
    }
    if protocol is not None:
        env['PI_IMAGE_PROTOCOL'] = protocol
    command = [
        pi, '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp',
        '--no-skills', '--no-prompt-templates', '--no-context-files', '--no-session',
        '-e', str(provider), '--model', 'tmux-image-official/local',
        '--tools', 'read', '--tui-mode', mode,
        'Read the local fixture',
    ]
    expect_upload = expand and settings.get('showImages', True) and protocol is None
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 0, 0))
    output = bytearray()
    initial = bytearray()
    process = subprocess.Popen(command, env=env, cwd=work, stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    try:
        read_until(master, output, DONE)
        read_until(master, output, SUMMARY)
        if expand:
            start = len(output)
            os.write(master, b'\x0f')
            if expect_upload:
                read_until(master, output, PLACEHOLDER, start=start)
            drain(master, output)
        initial.extend(output)
        if redraw:
            for _ in range(redraw):
                os.write(master, b'x')
                drain(master, output, 0.05)
            drain(master, output, 0.4)
        if resize:
            fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 80, 0, 0))
            process.send_signal(signal.SIGWINCH)
            drain(master, output, 0.8)
        if exit_after:
            os.write(master, b'\x03')
            drain(master, output, 0.3)
            os.write(master, b'\x03')
            drain(master, output, 0.5)
        if collapse or reopen:
            start = len(output)
            os.write(master, b'\x0f')
            drain(master, output, 0.8)
            assert len(output) > start
            if reopen:
                os.write(master, b'\x0f')
                read_until(master, output, PLACEHOLDER, start=len(output))
                drain(master, output, 0.8)
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)
        os.close(master)
    events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    if os.environ.get('PI_IMAGE_DEBUG'):
        (Path('/tmp') / f'tmux-image-official-{mode}-{name}.bin').write_bytes(output)
        (Path('/tmp') / f'tmux-image-official-{mode}-{name}.json').write_text(json.dumps(events, indent=2))
    initial_capture = Capture(bytes(initial), events, base64_data, image_id)
    capture = Capture(bytes(output), events, base64_data, image_id)
    expect_delete = expect_upload and collapse
    validate(initial_capture, base64_data, image_id, expect_upload)
    if reopen:
        assert len(capture.uploads()) == 2 * len(initial_capture.uploads()), (capture.summary(), initial_capture.summary())
        deletes = capture.actions('d')
        assert len(deletes) == 1, capture.summary()
        second_start = deletes[0]['index']
        second = [command for command in capture.uploads() if command['index'] > second_start]
        assert len(second) == len(initial_capture.uploads()), capture.summary()
        assert any(command['index'] > second_start for command in capture.actions('p')), capture.summary()
    else:
        validate_final(capture, initial_capture, image_id, expect_delete)
    capture.initial = initial_capture
    return capture


def dcs_span(raw, index):
    match = DCS.match(raw, index)
    assert match is not None
    return index, match.end()


def dcs_wrap(sequence):
    return b'\x1bPtmux;' + sequence.replace(b'\x1b', b'\x1b\x1b') + b'\x1b\\'


def negative_checks(capture, base64_data, image_id):
    uploads = capture.uploads()
    placements = capture.actions('p')
    assert uploads and placements, capture.summary()
    first_start, first_end = dcs_span(capture.raw, uploads[0]['index'])
    last_start, last_end = dcs_span(capture.raw, uploads[-1]['index'])
    placement_start, placement_end = dcs_span(capture.raw, placements[0]['index'])
    cases = {
        'missing_upload': capture.raw[:first_start] + capture.raw[first_end:],
        'missing_placement': capture.raw[:placement_start] + capture.raw[placement_end:],
        'missing_last_chunk': capture.raw[:last_start] + capture.raw[last_end:],
        'swapped_chunks': (
            capture.raw[:first_start] + capture.raw[last_start:last_end]
            + capture.raw[first_end:last_start] + capture.raw[first_start:first_end] + capture.raw[last_end:]
        ),
        'placement_before_upload': (
            capture.raw[:first_start] + capture.raw[placement_start:placement_end]
            + capture.raw[first_end:placement_start] + capture.raw[first_start:first_end] + capture.raw[placement_end:]
        ),
        'placement_before_last_chunk': (
            capture.raw[:last_start] + capture.raw[placement_start:placement_end]
            + capture.raw[last_start:placement_start] + capture.raw[placement_end:]
        ),
        'oversized_single_chunk': (
            capture.raw[:first_start]
            + dcs_wrap(b'\x1b_Ga=t,f=100,q=2,i=' + str(image_id).encode() + b';' + base64_data.encode() + b'\x1b\\')
            + capture.raw[last_end:]
        ),
    }
    checks = {}
    for name, raw in cases.items():
        mutated = Capture(raw, capture.events, base64_data, image_id)
        try:
            validate(mutated, base64_data, image_id, True)
        except AssertionError:
            checks[name] = 'rejected'
        else:
            checks[name] = 'accepted'
    assert all(value == 'rejected' for value in checks.values()), checks
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pi-bin', default=shutil.which('pi'))
    parser.add_argument('--mode', choices=('regular', 'fullscreen'), default='regular')
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if not args.pi_bin:
        parser.error('pi was not found; pass --pi-bin')
    pi = str(Path(args.pi_bin).absolute())
    provider = Path(__file__).with_name('tmux-image-official-provider.ts').resolve()
    version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
    reports = []
    with tempfile.TemporaryDirectory(prefix='pi-image-official-') as directory:
        root = Path(directory)
        for run in range(args.repeat):
            run_root = root / f'run-{run}'
            auto = run_case(pi, provider, run_root, args.mode, 'auto', {}, True)
            collapsed = run_case(pi, provider, run_root, args.mode, 'collapsed', {}, False)
            redraw = run_case(pi, provider, run_root, args.mode, 'redraw', {}, True, redraw=20)
            collapse = run_case(pi, provider, run_root, args.mode, 'collapse', {}, True, collapse=True)
            reopen = run_case(pi, provider, run_root, args.mode, 'reopen', {}, True, reopen=True)
            exit_after = run_case(pi, provider, run_root, args.mode, 'exit', {}, True, exit_after=True)
            resize = run_case(pi, provider, run_root, args.mode, 'resize', {}, True, resize=True)
            disabled = run_case(pi, provider, run_root, args.mode, 'disabled', {'showImages': False}, True)
            forced = run_case(pi, provider, run_root, args.mode, 'forced', {}, True, protocol='kitty')
            negative = negative_checks(auto, auto.base64_data, auto.image_id)
            reports.append({
                'auto': auto.summary(),
                'collapsed': collapsed.summary(),
                'redraw': redraw.summary(),
                'collapse': collapse.summary(),
                'reopen': reopen.summary(),
                'exit': exit_after.summary(),
                'resize': resize.summary(),
                'disabled': disabled.summary(),
                'forced': forced.summary(),
                'negative': negative,
            })
    result = {
        'pi_version': version,
        'host': '官方包 PTY，模拟 tmux 能力分支',
        'mode': args.mode,
        'runs': reports,
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
