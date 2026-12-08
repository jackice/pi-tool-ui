#!/usr/bin/env python3
"""G0-B：真实 tmux 双 pane 字节矩阵（B01 路由、B02 分片/交错）。

只使用官方 Pi 1.8.0 公开扩展路径；每个 pane 一个 Pi 进程，固定互异
image ID。源流由 tmux pipe-pane 捕获，外层流由合成 PTY client 捕获。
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
import struct
import subprocess
import tempfile
import termios
import time
import zlib

from tmux_image_fixture import png_fixture

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('official_probe', HERE / 'tmux-image-official.py')
probe = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(probe)
spec2 = importlib.util.spec_from_file_location('official_tmux', HERE / 'tmux-image-official-tmux.py')
official_tmux = importlib.util.module_from_spec(spec2)
assert spec2.loader is not None
spec2.loader.exec_module(official_tmux)
OuterCapture = official_tmux.OuterCapture


def noise_png(width=96, height=64):
    def chunk(kind, content):
        return struct.pack('>I', len(content)) + kind + content + struct.pack('>I', zlib.crc32(kind + content))
    raw = b''.join(b'\x00' + os.urandom(width * 3) for _ in range(height))
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 1)) + chunk(b'IEND', b''))


def wait_log(path, predicate, timeout=30, harness=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if harness is not None:
            while select.select([harness.master], [], [], 0)[0]:
                try:
                    data = os.read(harness.master, 65536)
                except OSError as error:
                    if error.errno == errno.EIO:
                        break
                    raise
                if not data:
                    break
                harness.output.extend(data)
        if path.exists():
            events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
            if predicate(events):
                return events
        time.sleep(0.03)
    raise AssertionError((path, 'log timeout'))


def read_until(master, output, needle, timeout=20, start=0):
    return probe.read_until(master, output, needle, timeout, start)


def drain(master, output, seconds=0.5):
    probe.drain(master, output, seconds)


def prepare_work(root, name, image, image_id, pi):
    work = root / name
    agent = work / 'agent'
    agent.mkdir(parents=True)
    (agent / 'settings.json').write_text(json.dumps({'terminal': {'showImages': True}}))
    (work / 'fixture.png').write_bytes(image)
    log = work / 'events.jsonl'
    script = work / 'run.sh'
    command = [
        pi, '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp',
        '--no-skills', '--no-prompt-templates', '--no-context-files', '--no-session',
        '-e', str(HERE / 'tmux-image-official-provider.ts'),
        '--model', 'tmux-image-official/local', '--tools', 'read', '--tui-mode', 'regular',
        'Read the local fixture',
    ]
    env = {
        'HOME': str(work), 'TERM': 'tmux-256color', 'PATH': os.environ['PATH'],
        'PI_HYPERLINKS': '0', 'PI_TELEMETRY': '0',
        'PI_TMUX_IMAGE_PROBE_LOG': str(log),
        'PI_TMUX_IMAGE_PROBE_IMAGE': 'fixture.png',
        'PI_TMUX_IMAGE_PROBE_ID': str(image_id),
    }
    script.write_text('#!/bin/sh\ncd ' + shlex.quote(str(work)) + '\nexec env '
                      + ' '.join(f'{key}={shlex.quote(value)}' for key, value in env.items())
                      + ' ' + shlex.join(command) + '\n')
    script.chmod(0o755)
    return work, log, script, base64.b64encode(image).decode('ascii')


class Harness:
    def __init__(self, root, tmux, pi):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.tmux = tmux
        self.pi = pi
        self.socket = root / 'tmux.sock'
        self.env = {'PATH': os.environ['PATH'], 'HOME': str(root), 'TERM': 'xterm-256color'}
        self.master = None
        self.client = None
        self.output = bytearray()

    def run(self, *args):
        return subprocess.run([self.tmux, '-S', str(self.socket), *args], env=self.env, cwd=self.root,
                              capture_output=True, text=True, timeout=10, check=True).stdout.strip()

    def start(self):
        self.run('-f', '/dev/null', 'new-session', '-d', '-s', 'probe', '-n', 'main', '/bin/sh')
        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 50, 120, 0, 0))
        self.client = subprocess.Popen(
            [self.tmux, '-u', '-S', str(self.socket), '-T', 'RGB', 'attach-session', '-t', 'probe'],
            env=self.env, cwd=self.root, stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
        )
        os.close(slave)
        deadline = time.monotonic() + 10
        while not self.run('list-clients', '-F', '#{client_name}'):
            assert self.client.poll() is None and time.monotonic() < deadline
            drain(self.master, self.output, 0.05)
        self.run('set-option', '-g', 'allow-passthrough', 'on')

    def pane(self, target):
        return self.run('display-message', '-p', '-t', target, '#{pane_id}')

    def launch(self, pane, script):
        self.run('send-keys', '-t', pane, '-l', f'sh {shlex.quote(str(script))}')
        self.run('send-keys', '-t', pane, 'Enter')

    def stop(self):
        if self.client is not None and self.client.poll() is None:
            self.client.terminate()
            try:
                self.client.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.client.kill()
        subprocess.run([self.tmux, '-S', str(self.socket), 'kill-server'], env=self.env,
                       capture_output=True, timeout=10)
        if self.master is not None:
            os.close(self.master)


def upload_payloads(capture, image_ids):
    payloads = {str(image_id): b'' for image_id in image_ids}
    open_id = None
    for command in capture.commands:
        if command['transfer'] != 'upload':
            continue
        if command['action'] == 't':
            open_id = command['params'].get('i')
        if open_id in payloads:
            payloads[open_id] += command['payload']
        if command['params'].get('m') == '0':
            open_id = None
    return payloads


def check_contiguous(capture, image_ids, bare=False):
    open_id = None
    seen = {str(image_id): {'uploads': 0, 'placement': 0} for image_id in image_ids}
    for command in capture.commands:
        params = command['params']
        if command['transfer'] == 'upload':
            if command['action'] == 't':
                open_id = params.get('i')
            image_id = open_id
            assert image_id is not None, ('continuation without open upload', command)
            seen[image_id]['uploads'] += 1
            if params.get('m') == '0':
                open_id = None
            continue
        if command['action'] == 'p':
            seen[params.get('i')]['placement'] += 1
        elif command['action'] == 'd':
            pass
    assert open_id is None, ('unterminated upload', open_id)
    for image_id in image_ids:
        assert seen[str(image_id)]['uploads'] >= 1 and seen[str(image_id)]['placement'] >= 1, seen


def setup_panes(harness, root, image, ids, high_entropy=False, panes=2, size=None):
    works = []
    for index in range(panes):
        work, log, script, b64 = prepare_work(root, f'pane-{index}', image if not high_entropy else noise_png(*(size or (96 + index, 64))), ids[index], harness.pi)
        works.append((work, log, script, b64))
    first = harness.pane('probe:main.0')
    pane_ids = [first]
    for _ in range(panes - 1):
        pane_ids.append(harness.run('split-window', '-hdP', '-F', '#{pane_id}', '-t', 'probe:main.0', '-c', str(root), '/bin/sh'))
    # Pane ids may be reordered by split; use list-panes left-to-right.
    pane_ids = harness.run('list-panes', '-t', 'probe:main', '-F', '#{pane_id}').splitlines()
    for pane, (_, _, script, _) in zip(pane_ids, works):
        harness.launch(pane, script)
    for _, log, _, _ in works:
        wait_log(log, lambda events: any(item.get('event') == 'render_result' for item in events), harness=harness)
    time.sleep(1.5)
    drain(harness.master, harness.output, 0.5)
    return pane_ids, works


def expand_all(harness, panes, logs, diagnostic=False, allow='on'):
    if diagnostic:
        harness.run('display-message', '-d', '7000', 'G0B_DIAGNOSTIC')
    harness.run('set-option', '-g', 'allow-passthrough', allow)
    for pane in panes:
        harness.run('send-keys', '-t', pane, 'C-o')


def capture_phase(harness, start, source_offsets, logs):
    drain(harness.master, harness.output, 1.0)
    outer = probe.Capture(bytes(harness.output[start:]), [], '', 0)
    sources = []
    for log in logs:
        source = log.parent / 'source.bin'
        data = source.read_bytes() if source.exists() else b''
        sources.append(probe.Capture(data[source_offsets[id(log)]:], [], '', 0))
    return outer, sources


def run_b01(harness, root, rounds):
    groups = []
    image = png_fixture(padding=7000)
    ids = [66051, 66052]
    for allow in ('on', 'all', 'off'):
        for diagnostic in ((False, True) if allow != 'off' else (False,)):
            # Fresh server per group for isolation.
            sub = Harness(root / f'{allow}-{diagnostic}', harness.tmux, harness.pi)
            sub.start()
            try:
                panes, works = setup_panes(sub, sub.root, image, ids)
                initial_start = len(sub.output)
                expand_all(sub, panes, [w[1] for w in works], diagnostic, allow)
                for log in [w[1] for w in works]:
                    wait_log(log, lambda events: any(item.get('event') == 'image_grid' for item in events), harness=sub)
                group_rounds = []
                for round_index in range(rounds):
                    if round_index == 0:
                        start = initial_start
                        source_start = {id(log): 0 for _, log, _, _ in works}
                        drain(sub.master, sub.output, 1.0)
                    else:
                        start = len(sub.output)
                        source_start = {id(log): (log.parent / 'source.bin').stat().st_size if (log.parent / 'source.bin').exists() else 0 for _, log, _, _ in works}
                        for pane in panes:
                            sub.run('send-keys', '-t', pane, 'C-o')
                        drain(sub.master, sub.output, 0.6)
                        for pane in panes:
                            sub.run('send-keys', '-t', pane, 'C-o')
                        if diagnostic:
                            sub.run('display-message', '-d', '7000', 'G0B_DIAGNOSTIC')
                        drain(sub.master, sub.output, 1.0)
                    outer = OuterCapture(bytes(sub.output[start:]), b'', 0)
                    if allow == 'off':
                        group_rounds.append({'allow': allow, 'diagnostic': diagnostic, 'off_apc': len(outer.commands), 'outer': outer.summary()})
                        sub.run('select-pane', '-t', panes[round_index % 2])
                        continue
                    try:
                        check_contiguous(outer, ids, bare=True)
                    except AssertionError as error:
                        group_rounds.append({'allow': allow, 'diagnostic': diagnostic, 'error': str(error), 'outer': outer.summary()})
                        sub.run('select-pane', '-t', panes[round_index % 2])
                        continue
                    sources = []
                    group_rounds.append({
                        'outer': outer.summary(),
                        'sources': sources,
                        'focused': sub.run('display-message', '-p', '#{pane_id}'),
                        'allow': allow,
                    })
                    sub.run('select-pane', '-t', panes[round_index % 2])
                groups.append({'allow': allow, 'diagnostic': diagnostic, 'rounds': group_rounds})
            finally:
                sub.stop()
    return groups


def run_b01_hidden(harness, root):
    image = png_fixture(padding=7000)
    sub = Harness(root / 'b01-hidden', harness.tmux, harness.pi)
    sub.start()
    try:
        sub.run('set-option', '-g', 'allow-passthrough', 'on')
        work, log, script, _ = prepare_work(sub.root, 'hidden-work', image, 66053, sub.pi)
        sub.run('run-shell', '-b', 'tmux new-window -d -t probe: -n hidden /bin/sh')
        pane = None
        deadline = time.monotonic() + 8
        while pane is None and time.monotonic() < deadline:
            try:
                pane = sub.run('list-panes', '-t', 'probe:hidden', '-F', '#{pane_id}')
            except subprocess.CalledProcessError:
                time.sleep(0.1)
        assert pane is not None, 'hidden pane not created'
        source = work / 'source.bin'
        sub.run('pipe-pane', '-O', '-t', pane, 'cat > ' + shlex.quote(str(source)))
        sub.launch(pane, script)
        wait_log(log, lambda events: any(item.get('event') == 'render_result' for item in events), harness=sub)
        time.sleep(1.0)
        start = len(sub.output)
        sub.run('send-keys', '-t', pane, 'C-o')
        events = wait_log(log, lambda items: any(item.get('event') == 'render_result' and item.get('expanded') for item in items), harness=sub)
        expanded = next(item for item in reversed(events) if item.get('event') == 'render_result' and item.get('expanded'))
        assert expanded['visible'] is False, expanded
        drain(sub.master, sub.output, 1.0)
        outer = OuterCapture(bytes(sub.output[start:]), b'', 0)
        source_bytes = source.read_bytes() if source.exists() else b''
        assert len(outer.commands) == 0, outer.summary()
        assert source_bytes.count(b'\x1bPtmux;') == 0, source_bytes.count(b'\x1bPtmux;')
        return {'visible': False, 'outer_apc': 0, 'source_dcs': 0}
    finally:
        sub.stop()


def read_slow(master, output, seconds=8.0, chunk=2048, delay=0.02):
    started = time.monotonic()
    arrivals = []
    total_bytes = 0
    while (time.monotonic() - started) < seconds:
        if select.select([master], [], [], delay)[0]:
            try:
                data = os.read(master, chunk)
            except OSError as error:
                if error.errno == errno.EIO:
                    break
                raise
            if not data:
                break
            output.extend(data)
            total_bytes += len(data)
            arrivals.append(time.monotonic() - started)
    gaps = [b - a for a, b in zip(arrivals, arrivals[1:])]
    return {
        'reads': len(arrivals),
        'bytes': total_bytes,
        'maxGapMs': round(max(gaps, default=0) * 1000, 1),
        'durationMs': round((time.monotonic() - started) * 1000, 1),
    }


def run_b02_backpressure(harness, root, mode, rounds):
    ids = [66051, 66052]
    sub = Harness(root / f'b02p-{mode[0]}', harness.tmux, harness.pi)
    sub.start()
    try:
        panes, works = setup_panes(sub, sub.root, noise_png(256, 256), ids, high_entropy=True, panes=2, size=(256, 256))
        for pane, (_, log, _, _) in zip(panes, works):
            source = log.parent / 'source.bin'
            sub.run('pipe-pane', '-O', '-t', pane, 'cat > ' + shlex.quote(str(source)))
        expand_all(sub, panes, [w[1] for w in works])
        for _, log, _, _ in works:
            wait_log(log, lambda events: any(item.get('event') == 'image_grid' for item in events), harness=sub)
        drain(sub.master, sub.output, 1.0)
        results = []
        for index in range(rounds):
            start = len(sub.output)
            order = panes if index % 2 == 0 else list(reversed(panes))
            for pane in order:
                sub.run('send-keys', '-t', pane, 'C-o')
            drain(sub.master, sub.output, 0.8)
            for pane in order:
                sub.run('send-keys', '-t', pane, 'C-o')
            slow = read_slow(sub.master, sub.output, seconds=8.0)
            drain(sub.master, sub.output, 1.0)
            outer = OuterCapture(bytes(sub.output[start:]), b'', 0)
            check_contiguous(outer, ids, bare=True)
            results.append({
                'slow': slow,
                'outer': outer.summary(),
                'backpressureObserved': slow['maxGapMs'] >= 100 or slow['durationMs'] >= 2000,
            })
        return {'mode': mode, 'rounds': results}
    finally:
        sub.stop()


def run_b02(harness, root, rounds, mode):
    ids = [66051, 66052]
    sub = Harness(root / f'b02-{mode}', harness.tmux, harness.pi)
    sub.start()
    try:
        panes, works = setup_panes(sub, sub.root, noise_png(), ids, high_entropy=True)
        for pane, (_, log, _, _) in zip(panes, works):
            source = log.parent / 'source.bin'
            sub.run('pipe-pane', '-O', '-t', pane, 'cat > ' + shlex.quote(str(source)))
        expand_all(sub, panes, [w[1] for w in works])
        for _, log, _, _ in works:
            wait_log(log, lambda events: any(item.get('event') == 'image_grid' for item in events), harness=sub)
        drain(sub.master, sub.output, 1.0)
        results = []
        source_offsets = {id(log): ((log.parent / 'source.bin').stat().st_size if (log.parent / 'source.bin').exists() else 0) for _, log, _, _ in works}
        for round_index in range(rounds):
            source_start = {id(log): (log.parent / 'source.bin').stat().st_size if (log.parent / 'source.bin').exists() else 0 for _, log, _, _ in works}
            start = len(sub.output)
            # collapse and expand in alternating order
            order = panes if round_index % 2 == 0 else list(reversed(panes))
            for pane in order:
                sub.run('send-keys', '-t', pane, 'C-o')
            drain(sub.master, sub.output, 0.8)
            for pane in order:
                sub.run('send-keys', '-t', pane, 'C-o')
            drain(sub.master, sub.output, 1.0)
            outer = OuterCapture(bytes(sub.output[start:]), b'', 0)
            check_contiguous(outer, ids, bare=True)
            time.sleep(0.3)
            source_summaries = []
            outer_payloads = upload_payloads(outer, ids)
            for index, (_, log, _, _) in enumerate(works):
                source = log.parent / 'source.bin'
                data = source.read_bytes() if source.exists() else b''
                capture = probe.Capture(data[source_start[id(log)]:], [], '', 0)
                check_contiguous(capture, [ids[index]])
                payloads = upload_payloads(capture, [ids[index]])
                assert payloads[str(ids[index])] == outer_payloads[str(ids[index])], (index, len(payloads[str(ids[index])]), len(outer_payloads[str(ids[index])]))
                source_summaries.append(capture.summary())
            results.append({'outer': outer.summary(), 'sources': source_summaries, 'start_order': order})
        return {'mode': mode, 'rounds': results}
    finally:
        sub.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pi-bin', default=shutil.which('pi'))
    parser.add_argument('--mode', choices=('regular', 'fullscreen'), default='regular')
    parser.add_argument('--case', choices=('B01', 'B02'), required=True)
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--rounds', type=int, default=0)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--backpressure', action='store_true')
    args = parser.parse_args()
    if not args.pi_bin:
        parser.error('pi was not found')
    tmux = shutil.which('tmux')
    assert tmux, 'tmux required'
    pi = str(Path(args.pi_bin).absolute())
    version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
    rounds = args.rounds or (10 if args.case == 'B01' else 20)
    report = {'pi_version': version, 'host': '真实 tmux 3.8 双 pane + 合成外层 PTY', 'case': args.case, 'mode': args.mode, 'runs': []}
    with tempfile.TemporaryDirectory(prefix='pi-g0b-') as directory:
        root = Path(directory)
        for run_index in range(args.repeat):
            run_root = root / f'run-{run_index}'
            harness = Harness(run_root, tmux, pi)
            harness.start()
            try:
                if args.case == 'B01':
                    report['runs'].append({'b01': run_b01(harness, run_root, rounds), 'hidden': run_b01_hidden(harness, run_root)})
                else:
                    if args.backpressure:
                        report['runs'].append({'b02_backpressure': run_b02_backpressure(harness, run_root, args.mode, max(1, args.rounds or 3))})
                    else:
                        report['runs'].append({'b02': run_b02(harness, run_root, rounds, args.mode)})
            finally:
                harness.stop()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
