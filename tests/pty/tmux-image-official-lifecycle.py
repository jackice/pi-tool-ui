#!/usr/bin/env python3
"""验证官方 Pi 图片探针在 reload/new/session switch/history restore 下的清理与重传。"""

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

DONE = probe.DONE
SUMMARY = probe.SUMMARY
PLACEHOLDER = probe.PLACEHOLDER
IMAGE_ID = 66051


def read_until(master, output, needle, timeout=20, start=0):
    return probe.read_until(master, output, needle, timeout, start)


def drain(master, output, seconds=1.0):
    probe.drain(master, output, seconds)


def drain_idle(master, output, idle=0.4, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not select.select([master], [], [], idle)[0]:
            return
        try:
            data = os.read(master, 65536)
        except OSError as error:
            if error.errno == errno.EIO:
                return
            raise
        if not data:
            return
        output.extend(data)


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
        time.sleep(0.05)
    latest = []
    if path.exists():
        latest = [json.loads(line) for line in path.read_text().splitlines() if line.strip()][-10:]
    raise AssertionError((path, 'log condition timeout', latest))


def spawn(pi, provider, work, session_dir, session_path=None, prompt='Read the local fixture', extra_env=None):
    agent = work / 'agent'
    agent.mkdir(parents=True, exist_ok=True)
    (agent / 'settings.json').write_text(json.dumps({'terminal': {'showImages': True}}))
    (work / 'fixture.png').write_bytes(png_fixture(padding=7000))
    log = work / 'events.jsonl'
    if log.exists():
        log.unlink()
    base64_data = base64.b64encode((work / 'fixture.png').read_bytes()).decode('ascii')
    env = {
        'PATH': os.environ['PATH'],
        'HOME': str(work),
        'TERM': 'tmux-256color',
        'TMUX': str(work / 'unused.sock') + ',1,0',
        'PI_HYPERLINKS': '0',
        'PI_TELEMETRY': '0',
        'PI_TMUX_IMAGE_PROBE_LOG': str(log),
        'PI_TMUX_IMAGE_PROBE_IMAGE': 'fixture.png',
        'PI_TMUX_IMAGE_PROBE_ID': str(IMAGE_ID),
        'PI_IMAGE_EXIT_PATH': 'terminal-write',
    }
    if extra_env:
        env.update(extra_env)
    command = [
        pi, '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp',
        '--no-skills', '--no-prompt-templates', '--no-context-files',
        '-e', str(provider), '--model', 'tmux-image-official/local',
        '--tools', 'read', '--tui-mode', 'regular',
    ]
    if session_path is not None:
        command += ['--session', str(session_path)]
    else:
        command += ['--session-dir', str(session_dir)]
    if prompt is not None:
        command.append(prompt)
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 0, 0))
    process = subprocess.Popen(command, env=env, cwd=work, stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    output = bytearray()
    return process, master, output, log, base64_data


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


def capture_phase(output, start, base64_data):
    return probe.Capture(bytes(output[start:]), [], base64_data, IMAGE_ID)


def expand(master, output, start):
    os.write(master, b'\x0f')
    cell = read_until(master, output, PLACEHOLDER, start=start)
    read_until(master, output, b'\x1b[?2026l', start=cell)
    drain_idle(master, output)


def send(master, text):
    os.write(master, (text + '\r').encode())


def send_slash(master, text):
    os.write(master, text.encode())
    time.sleep(0.3)
    os.write(master, b'\r')
    time.sleep(0.3)
    os.write(master, b'\r')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pi-bin', default=shutil.which('pi'))
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if not args.pi_bin:
        parser.error('pi was not found; pass --pi-bin')
    pi = str(Path(args.pi_bin).absolute())
    provider = HERE / 'tmux-image-official-provider.ts'
    version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
    report = {'pi_version': version, 'host': '官方包 PTY，模拟 tmux 能力分支', 'cases': {}}

    with tempfile.TemporaryDirectory(prefix='pi-image-lifecycle-') as directory:
        root = Path(directory)
        work = root / 'main'
        sessions = work / 'sessions'
        process, master, output, log, base64_data = spawn(pi, provider, work, sessions)
        try:
            read_until(master, output, DONE)
            read_until(master, output, SUMMARY)
            initial = wait_log(log, lambda events: any(item.get('event') == 'session_start' for item in events))
            session_a = next(item['sessionFile'] for item in initial if item.get('event') == 'session_start' and item.get('sessionFile'))
            expand(master, output, len(output))

            # reload：旧 ID 定向删除，随后历史重放重新上传；read 不重复执行。
            reload_start = len(output)
            send(master, '/reload')
            read_until(master, output, b'Reloaded keybindings, extensions', timeout=20, start=reload_start)
            try:
                wait_log(log, lambda events: any(item.get('event') == 'session_shutdown' and item.get('reason') == 'reload' for item in events)
                         and sum(1 for item in events if item.get('event') == 'session_start') >= 2)
            except AssertionError:
                Path('/tmp/lifecycle-fail.out').write_bytes(output)
                Path('/tmp/lifecycle-fail.log').write_text(log.read_text())
                raise
            read_until(master, output, PLACEHOLDER, timeout=20, start=reload_start)
            drain(master, output, 1.0)
            reload_capture = capture_phase(output, reload_start, base64_data)
            reload_summary = reload_capture.summary()
            assert reload_summary['deletes'] == 1 and reload_summary['uploads'] > 0, reload_summary
            assert reload_capture.actions('d')[0]['index'] < reload_capture.uploads()[0]['index'], reload_summary
            events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
            assert sum(1 for item in events if item.get('event') == 'tool_call') == 1, events
            report['cases']['reload'] = {'bytes': reload_summary, 'read_calls': 1}

            # new：旧 ID 删除，新会话不再上传。
            new_start = len(output)
            send(master, '/new')
            read_until(master, output, b'New session started', timeout=20, start=new_start)
            events = wait_log(log, lambda items: any(item.get('event') == 'session_shutdown' and item.get('reason') == 'new' for item in items)
                              and any(item.get('event') == 'session_start' and item.get('reason') == 'new' for item in items))
            drain(master, output, 1.0)
            new_capture = capture_phase(output, new_start, base64_data)
            new_summary = new_capture.summary()
            assert new_summary['deletes'] == 1, new_summary
            last_delete = new_capture.actions('d')[-1]
            delete_end = probe.dcs_span(new_capture.raw, last_delete['index'])[1]
            new_tail = new_capture.raw[delete_end:]
            assert probe.PLACEHOLDER not in new_tail, (new_summary, new_tail[-500:])
            assert not probe.Capture(new_tail, [], base64_data, IMAGE_ID).uploads(), new_summary
            session_b = next(item['sessionFile'] for item in reversed(events)
                             if item.get('event') == 'session_start' and item.get('reason') == 'new' and item.get('sessionFile'))
            events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
            assert sum(1 for item in events if item.get('event') == 'tool_call') == 1, events
            report['cases']['new'] = {'bytes': new_summary, 'read_calls': 1}

        finally:
            stop(process, master, output)
            os.close(master)

        # switch：重开 A 后切到空会话 B，旧图片定向删除且 B 不上传。
        switch_work = root / 'switch'
        switch_work.mkdir()
        process, master, output, log, base64_data = spawn(pi, provider, switch_work, sessions, session_path=session_a, prompt=None,
                                                          extra_env={'PI_IMAGE_SWITCH_TARGET': str(session_b)})
        try:
            read_until(master, output, DONE)
            read_until(master, output, SUMMARY)
            expand(master, output, 0)
            os.write(master, b'\x1b')
            time.sleep(0.3)
            os.write(master, b'\x15')
            switch_start = len(output)
            send_slash(master, '/image-probe-switch empty')
            try:
                events = wait_log(log, lambda items: any(item.get('event') == 'switch_with_session' and item.get('target') == str(session_b) for item in items), master=master, output=output)
            except AssertionError:
                Path('/tmp/switch-fail.out').write_bytes(output)
                Path('/tmp/switch-fail.log').write_text(log.read_text())
                raise
            drain(master, output, 1.0)
            switch_capture = capture_phase(output, switch_start, base64_data)
            switch_summary = switch_capture.summary()
            assert switch_summary['deletes'] == 1, (switch_summary, session_b)
            last_delete = switch_capture.actions('d')[-1]
            delete_end = probe.dcs_span(switch_capture.raw, last_delete['index'])[1]
            switch_tail = switch_capture.raw[delete_end:]
            assert probe.PLACEHOLDER not in switch_tail, (switch_summary, switch_tail[-500:])
            assert not probe.Capture(switch_tail, [], base64_data, IMAGE_ID).uploads(), switch_summary
            report['cases']['switch_to_empty'] = {'bytes': switch_summary, 'from': session_a, 'to': session_b}
        finally:
            stop(process, master, output)
            os.close(master)

        # history restore：重开 A，历史中的图片重新上传，read 不执行；退出删除。
        restore_work = root / 'restore'
        restore_work.mkdir()
        process, master, output, log, base64_data = spawn(pi, provider, restore_work, sessions, session_path=session_a, prompt=None)
        try:
            read_until(master, output, DONE)
            read_until(master, output, SUMMARY)
            expand(master, output, 0)
            history_capture = capture_phase(output, 0, base64_data)
            history_summary = history_capture.summary()
            events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
            assert history_summary['uploads'] > 0 and history_summary['placements'] > 0, history_summary
            assert not any(item.get('event') == 'tool_call' for item in events), events
            exit_start = len(output)
            stop(process, master, output)
            exit_capture = capture_phase(output, exit_start, base64_data)
            exit_summary = exit_capture.summary()
            assert exit_summary['deletes'] == 1, exit_summary
            report['cases']['history_restore'] = {
                'bytes': history_summary,
                'read_calls': 0,
                'exit': exit_summary,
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
