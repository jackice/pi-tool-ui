#!/usr/bin/env python3
"""G0-B B03：官方包真实 read + 合成图片工具的顺序/清理探针。"""

import argparse
import base64
import errno
import fcntl
import importlib.util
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

from tmux_image_fixture import png_fixture

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('official_probe', HERE / 'tmux-image-official.py')
probe = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(probe)


def wait_log(path, predicate, timeout=25, master=None, output=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if master is not None and output is not None:
            while select.select([master], [], [], 0)[0]:
                try:
                    data = os.read(master, 65536)
                except OSError as error:
                    if error.errno == errno.EIO:
                        break
                    raise
                if not data:
                    break
                output.extend(data)
        if path.exists():
            events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
            if predicate(events):
                return events
        time.sleep(0.03)
    raise AssertionError((path, 'log timeout'))


def spawn(pi, provider, work, show_images=True):
    agent = work / 'agent'
    agent.mkdir(parents=True, exist_ok=True)
    (agent / 'settings.json').write_text(json.dumps({'terminal': {'showImages': show_images}}))
    image = png_fixture(padding=7000)
    (work / 'fixture.png').write_bytes(image)
    log = work / 'events.jsonl'
    env = {
        'PATH': os.environ['PATH'], 'HOME': str(work), 'TERM': 'tmux-256color',
        'TMUX': str(work / 'unused.sock') + ',1,0',
        'PI_HYPERLINKS': '0', 'PI_TELEMETRY': '0',
        'PI_TMUX_IMAGE_PROBE_LOG': str(log),
        'PI_TMUX_IMAGE_PROBE_IMAGE': 'fixture.png',
        'PI_TMUX_IMAGE_PROBE_ID': '66051',
        'PI_IMAGE_ORDER_PROBE': '1',
        'PI_IMAGE_EXIT_PATH': 'terminal-write',
    }
    command = [
        pi, '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp',
        '--no-skills', '--no-prompt-templates', '--no-context-files', '--no-session',
        '-e', str(provider), '--model', 'tmux-image-official/local',
        '--tools', 'read,image-order-probe', '--tui-mode', 'regular', 'Run both image probes',
    ]
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 0, 0))
    process = subprocess.Popen(command, env=env, cwd=work, stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    return process, master, bytearray(), log, base64.b64encode(image).decode('ascii')


def stop(process, master, output):
    if process.poll() is None:
        try:
            os.write(master, b'\x03')
            probe.drain(master, output, 0.2)
            os.write(master, b'\x03')
        except OSError:
            pass
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if select.select([master], [], [], 0.1)[0]:
            try:
                data = os.read(master, 65536)
            except OSError as error:
                if error.errno == errno.EIO:
                    break
                raise
            if not data:
                break
            output.extend(data)
        if process.poll() is not None:
            break
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pi-bin', default=shutil.which('pi'))
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if not args.pi_bin:
        parser.error('pi was not found')
    pi = str(Path(args.pi_bin).absolute())
    provider = HERE / 'tmux-image-official-provider.ts'
    version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
    report = {'pi_version': version, 'host': '官方包 PTY，模拟 tmux 能力分支', 'cases': {}}

    with tempfile.TemporaryDirectory(prefix='pi-g0b-b03-') as directory:
        root = Path(directory)
        work = root / 'order'
        work.mkdir()
        process, master, output, log, base64_data = spawn(pi, provider, work)
        try:
            probe.read_until(master, output, b'TMUX_IMAGE_OFFICIAL_DONE', timeout=30)
            try:
                events = wait_log(log, lambda items: sum(1 for item in items if item.get('event') in ('render_result', 'order_render')) >= 2, master=master, output=output)
            except AssertionError:
                Path('/tmp/b03-log.txt').write_text(log.read_text() if log.exists() else '')
                raise
            assert any(item.get('event') == 'render_result' and item.get('toolCallId') == 'official-read' for item in events)
            assert any(item.get('event') == 'order_render' for item in events)
            start = len(output)
            os.write(master, b'\x0f')
            probe.read_until(master, output, probe.PLACEHOLDER, timeout=20, start=start)
            probe.drain(master, output, 1.0)
            expanded = probe.Capture(bytes(output[start:]), [], base64_data, 66051)
            ids = {item['params'].get('i') for item in expanded.uploads() if item['action'] == 't'}
            assert ids == {'66051', '66052'}, ids
            assert len(expanded.actions('p')) == 2, expanded.summary()
            assert expanded.placeholder_count() > 0, expanded.summary()
            order_text = bytes(output[start:])
            assert order_text.find(b'ORDER_TEXT_BEFORE') >= 0 and order_text.find(b'ORDER_TEXT_AFTER') >= 0

            redraw_start = len(output)
            for _ in range(20):
                os.write(master, b'x')
                probe.drain(master, output, 0.03)
            probe.drain(master, output, 0.5)
            redraw = probe.Capture(bytes(output[redraw_start:]), [], base64_data, 66051)
            assert not redraw.uploads(), redraw.summary()

            collapse_start = len(output)
            os.write(master, b'\x0f')
            probe.drain(master, output, 1.0)
            collapse = probe.Capture(bytes(output[collapse_start:]), [], base64_data, 66051)
            delete_ids = {item['params'].get('i') for item in collapse.actions('d')}
            assert {'66051', '66052'} <= delete_ids, collapse.summary()

            reopen_start = len(output)
            os.write(master, b'\x0f')
            probe.read_until(master, output, probe.PLACEHOLDER, timeout=20, start=reopen_start)
            probe.drain(master, output, 0.8)

            exit_start = len(output)
            stop(process, master, output)
            exit_capture = probe.Capture(bytes(output[exit_start:]), [], base64_data, 66051)
            report['cases']['order'] = {
                'ids': sorted(ids),
                'placements': len(expanded.actions('p')),
                'placeholders': expanded.placeholder_count(),
                'redrawUploads': len(redraw.uploads()),
                'collapseDeletes': sorted(delete_ids),
                'reopenPlaceholders': probe.Capture(bytes(output[reopen_start:]), [], base64_data, 66051).placeholder_count(),
                'exitDeletes': sorted(item['params'].get('i') for item in exit_capture.actions('d')),
            }
        finally:
            try:
                os.close(master)
            except OSError:
                pass
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
