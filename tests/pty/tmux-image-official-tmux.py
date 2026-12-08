#!/usr/bin/env python3
"""在真实 tmux 3.8 中验证官方 Pi 1.8.0 图片探针的几何与可见性。

使用隔离 socket、合成外层 PTY 客户端和真实 pane。只读取 tmux 公开格式变量；
不修改用户 tmux 配置，不启动 Ghostty。
"""

import argparse
import base64
import errno
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import pty
import re
import select
import shlex
import shutil
import signal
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

APC = re.compile(rb'\x1b_G([^;\x1b]*)(?:;([^\x1b]*))?\x1b\\')


class OuterCapture:
    def __init__(self, raw, base64_data, image_id):
        self.raw = raw
        self.base64_data = base64_data
        self.image_id = image_id
        self.commands = []
        open_upload = False
        for match in APC.finditer(raw):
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
            self.commands.append({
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

    def placeholder_count(self):
        return self.raw.count(probe.PLACEHOLDER)

    def summary(self):
        return {
            'apc_commands': len(self.commands),
            'uploads': len(self.uploads()),
            'placements': len(self.actions('p')),
            'deletes': len(self.actions('d')),
            'placeholder_cells': self.placeholder_count(),
            'wrapped_dcs': self.raw.count(b'\x1bPtmux;'),
        }


def read_until(master, output, needle, timeout=20, start=0):
    return probe.read_until(master, output, needle, timeout, start)


def drain(master, output, seconds=0.8):
    probe.drain(master, output, seconds)


def wait_log(path, predicate, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
            if predicate(events):
                return events
        time.sleep(0.05)
    raise AssertionError((path, 'log condition timeout'))


def build_work(root, name, pi, provider, extra_env=None, mode='regular'):
    work = root / name
    agent = work / 'agent'
    agent.mkdir(parents=True)
    (agent / 'settings.json').write_text(json.dumps({'terminal': {'showImages': True}}))
    (work / 'fixture.png').write_bytes(png_fixture(padding=7000))
    log = work / 'events.jsonl'
    script = work / 'run.sh'
    command = [
        pi, '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp',
        '--no-skills', '--no-prompt-templates', '--no-context-files', '--no-session',
        '-e', str(provider), '--model', 'tmux-image-official/local',
        '--tools', 'read', '--tui-mode', mode,
        'Read the local fixture',
    ]
    env = {
        'HOME': str(work),
        'TERM': 'tmux-256color',
        'PATH': os.environ['PATH'],
        'PI_HYPERLINKS': '0',
        'PI_TELEMETRY': '0',
        'PI_TMUX_IMAGE_PROBE_LOG': str(log),
        'PI_TMUX_IMAGE_PROBE_IMAGE': 'fixture.png',
        'PI_TMUX_IMAGE_PROBE_ID': '66051',
        'PI_IMAGE_EXIT_PATH': os.environ.get('PI_IMAGE_EXIT_PATH', ''),
    }
    if extra_env:
        env.update(extra_env)
    script.write_text('#!/bin/sh\ncd ' + shlex.quote(str(work)) + '\nexec env '
                      + ' '.join(f'{key}={shlex.quote(value)}' for key, value in env.items())
                      + ' ' + shlex.join(command) + '\n')
    script.chmod(0o755)
    return work, log, script


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pi-bin', default=shutil.which('pi'))
    parser.add_argument('--out', type=Path)
    parser.add_argument('--mode', choices=('regular', 'fullscreen'), default='regular')
    parser.add_argument('--exit-signal', action='store_true')
    args = parser.parse_args()
    if not args.pi_bin:
        parser.error('pi was not found; pass --pi-bin')
    tmux = shutil.which('tmux')
    assert tmux, 'tmux is required'
    pi = str(Path(args.pi_bin).absolute())
    provider = HERE / 'tmux-image-official-provider.ts'
    version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
    tmux_version = subprocess.run([tmux, '-V'], capture_output=True, text=True, check=True).stdout.strip()

    with tempfile.TemporaryDirectory(prefix='pi-image-official-tmux-') as directory:
        root = Path(directory)
        socket = root / 'tmux.sock'
        server_env = {'PATH': os.environ['PATH'], 'HOME': str(root), 'TERM': 'xterm-256color'}

        def run(*arguments, check=True):
            return subprocess.run(
                [tmux, '-S', str(socket), *arguments], env=server_env, cwd=root,
                check=check, capture_output=True, text=True, timeout=10,
            ).stdout.strip()

        run('-f', '/dev/null', 'new-session', '-d', '-s', 'probe', '-n', 'main', '/bin/sh')
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 100, 0, 0))
        client = subprocess.Popen(
            [tmux, '-u', '-S', str(socket), '-T', 'RGB', 'attach-session', '-t', 'probe'],
            env=server_env, cwd=root, stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
        )
        os.close(slave)
        output = bytearray()
        try:
            deadline = time.monotonic() + 10
            while not run('list-clients', '-F', '#{client_name}'):
                assert client.poll() is None, 'tmux client exited before attaching'
                assert time.monotonic() < deadline, 'tmux client did not attach'
                drain(master, output, 0.05)
            run('set-option', '-g', 'allow-passthrough', 'on')

            work, log, script = build_work(root, 'main-work', pi, provider, mode=args.mode)
            run('send-keys', '-t', 'probe:main.0', '-l', f'sh {shlex.quote(str(script))}')
            run('send-keys', '-t', 'probe:main.0', 'Enter')
            read_until(master, output, probe.DONE, timeout=30)
            read_until(master, output, probe.SUMMARY, timeout=30)

            geometry_text = run('display-message', '-p', '-t', 'probe:main.0',
                                '#{client_cell_width},#{client_cell_height},#{client_flags},#{window_active},#{session_attached}')
            geometry_fields = geometry_text.split(',')
            cell_width = int(geometry_fields[0])
            cell_height = int(geometry_fields[1])
            assert cell_width >= 0 and cell_height >= 0, geometry_text

            if os.environ.get('PI_TMUX_DEBUG'):
                print('geometry_text', geometry_text)
                print('events', log.read_text())
            before = len(output)
            run('send-keys', '-t', 'probe:main.0', 'C-o')
            read_until(master, output, probe.PLACEHOLDER, timeout=20, start=before)
            drain(master, output, 1.0)

            fixture = (work / 'fixture.png').read_bytes()
            base64_data = base64.b64encode(fixture).decode('ascii')
            capture = OuterCapture(bytes(output), base64_data, 66051)
            summary = capture.summary()
            assert summary['uploads'] > 0 and summary['placements'] > 0, summary
            assert summary['placeholder_cells'] > 0, summary
            assert summary['wrapped_dcs'] == 0, summary
            assert capture.uploads()[0]['index'] < capture.actions('p')[0]['index'], summary
            assert capture.actions('p')[0]['index'] < bytes(output).find(probe.PLACEHOLDER), summary
            assert b''.join(command['payload'] for command in capture.uploads()) == base64_data.encode('ascii'), summary

            events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
            grid = next(event for event in events if event['event'] == 'image_grid')
            expected_cell = {'widthPx': cell_width, 'heightPx': cell_height} if cell_width > 0 else {'widthPx': 9, 'heightPx': 18}
            assert grid['cellSize'] == expected_cell, (grid, geometry_text)
            assert grid['tmuxGeometry']['windowActive'] is True, grid
            assert grid['tmuxGeometry']['clients'] == 1, grid

            signal_pid = None
            overlay_start = len(output)
            run('send-keys', '-t', 'probe:main.0', '-l', '/image-probe-overlay')
            run('send-keys', '-t', 'probe:main.0', 'Enter')
            read_until(master, output, b'IMAGE_PROBE_OVERLAY', timeout=20, start=overlay_start)
            overlay_marker = bytes(output).find(b'IMAGE_PROBE_OVERLAY', overlay_start)
            run('send-keys', '-t', 'probe:main.0', 'Escape')
            read_until(master, output, probe.PLACEHOLDER, timeout=20, start=overlay_marker)
            drain(master, output, 0.8)
            overlay_bytes = bytes(output[overlay_marker:])
            overlay = {
                'marker': True,
                'placeholdersAfterClose': overlay_bytes.count(probe.PLACEHOLDER),
                'overlayUploads': OuterCapture(overlay_bytes, base64_data, 66051).summary()['uploads'],
            }
            assert overlay['placeholdersAfterClose'] > 0, overlay
            assert overlay['overlayUploads'] == 0, overlay

            exit_start = len(output)
            if args.exit_signal:
                pane_pid = int(run('display-message', '-p', '-t', 'probe:main.0', '#{pane_pid}'))
                children = subprocess.check_output(['pgrep', '-P', str(pane_pid)], text=True).split()
                signal_pid = int(children[-1])
                os.kill(signal_pid, signal.SIGTERM)
            else:
                run('send-keys', '-t', 'probe:main.0', 'C-c')
                drain(master, output, 0.3)
                run('send-keys', '-t', 'probe:main.0', 'C-c')
            drain(master, output, 1.0)
            exit_capture = OuterCapture(bytes(output)[exit_start:], base64_data, 66051)
            exit_summary = exit_capture.summary()
            if os.environ.get('PI_IMAGE_EXIT_PATH') == 'terminal-write':
                assert exit_summary['deletes'] == 1, exit_summary
            exit_events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
            exit_events = [item for item in exit_events if item.get('event') in ('session_shutdown', 'exit_terminal_write', 'exit_terminal_write_error', 'session_shutdown_invalidate', 'image_delete')]

            hidden_work, hidden_log, hidden_script = build_work(root, 'hidden-work', pi, provider, mode=args.mode)
            run('new-window', '-d', '-t', 'probe:', '-n', 'hidden', '/bin/sh')
            run('send-keys', '-t', 'probe:hidden.0', '-l', f'sh {shlex.quote(str(hidden_script))}')
            run('send-keys', '-t', 'probe:hidden.0', 'Enter')
            hidden_events = wait_log(hidden_log, lambda items: any(item.get('event') == 'render_result' for item in items))
            assert any(item.get('event') == 'tool_call' for item in hidden_events), hidden_events
            hidden_before = len(output)
            run('send-keys', '-t', 'probe:hidden.0', 'C-o')
            hidden_events = wait_log(hidden_log, lambda items: any(item.get('event') == 'render_result' and item.get('expanded') for item in items))
            hidden_result = next(item for item in reversed(hidden_events) if item.get('event') == 'render_result' and item.get('expanded'))
            assert hidden_result['visible'] is False, hidden_result
            assert not any(item.get('event') == 'image_grid' for item in hidden_events), hidden_events
            drain(master, output, 0.5)
            hidden_after = bytes(output[hidden_before:])
            assert hidden_after.count(probe.PLACEHOLDER) == 0, hidden_after
            assert OuterCapture(hidden_after, base64_data, 66051).summary()['uploads'] == 0, hidden_after

            result = {
                'pi_version': version,
                'tmux_version': tmux_version,
                'host': '真实 tmux 3.8 + 合成外层 PTY，未使用 Ghostty',
                'mode': args.mode,
                'exitSignal': args.exit_signal,
                'signalPid': signal_pid if args.exit_signal else None,
                'visible': {
                    'geometry': {'cellWidthPx': cell_width, 'cellHeightPx': cell_height, 'raw': geometry_text},
                    'providerGeometry': grid['tmuxGeometry'],
                    'cellSize': grid['cellSize'],
                    'grid': {'columns': grid['columns'], 'rows': grid['rows']},
                    'bytes': summary,
                },
                'overlay': overlay,
                'exit': exit_summary,
                'exitEvents': exit_events,
                'hidden': {
                    'visible': hidden_result['visible'],
                    'imageGridEvents': 0,
                    'outerUploads': 0,
                },
            }
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
            print(json.dumps(result, ensure_ascii=False, indent=2))
        finally:
            if client.poll() is None:
                client.terminate()
            try:
                client.wait(timeout=3)
            except subprocess.TimeoutExpired:
                client.kill()
                client.wait(timeout=2)
            run('kill-server', check=False)
            os.close(master)


if __name__ == '__main__':
    main()
