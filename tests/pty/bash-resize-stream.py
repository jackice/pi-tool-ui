import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import signal
import struct
import subprocess
import tempfile
import termios
import time

import pyte

from terminal import capture_tui


pi = os.environ.get('PI_BIN') or __import__('shutil').which('pi')
assert pi, '需要显式 PI_BIN'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
expected = os.environ.get('PI_EXPECT_VERSION')
assert expected is None or version == expected, (version, expected)
assert version in ('1.7.0', '1.8.0'), f'不支持的 Pi 版本: {version}'
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
provider = repo / 'tests/pty/bash-cases-provider.ts'
transition = os.environ.get('PI_BASH_INVALIDATE_PROBE') == 'transition'
cancel_replay = os.environ.get('PI_BASH_INVALIDATE_PROBE') == 'cancel-replay'
fold = os.environ.get('PI_BASH_INVALIDATE_PROBE') == 'fold'
if transition or cancel_replay or fold:
    provider = repo / 'tests/pty/bash-viewport-provider.ts'


def feed(data, columns):
    screen = pyte.Screen(columns, 60)
    pyte.Stream(screen).feed(data.decode(errors='replace'))
    return [line.rstrip() for line in screen.display]


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-resize-') as directory:
    root = Path(directory)
    agent = root / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [os.environ.get('PI_TOOL_UI_PROBE_PACKAGE', str(repo))],
        'toolUi': {'enabled': True, 'tools': {'bash': {
            'enabled': True,
            **({'layout': 'omp', 'runningAnimation': True, 'stableStreamingViewport': True} if transition or cancel_replay or fold else {}),
        }}},
    }))
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(root / 'events.jsonl'),
               PI_TOOL_UI_PROBE_RENDER='0')

    session = root / 'abort-session.jsonl'
    session_arg = ['--session', str(session)] if cancel_replay else ['--no-session']
    provider_model = 'tool-ui-bash-viewport/local' if transition or cancel_replay or fold else 'tool-ui-probe/local'
    probe_mode = 'budget-on' if cancel_replay or fold else 'transition' if transition else '0'

    def run(case, marker, resize=None, cols=100, rows=60):
        env_case = dict(env, PI_BASH_CASE=case, PI_BASH_INVALIDATE_PROBE=probe_mode)
        if fold:
            env_case['PI_BASH_PROBE_WORKLOAD'] = 'fold'
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
        output = bytearray()
        try:
            with subprocess.Popen([pi, '--offline', '--no-approve', '--no-mcp', '-nc', *session_arg,
                                   '-e', str(provider), '--model', provider_model, '--tools', 'bash',
                                   'Run the local bash'], stdin=slave, stdout=slave, stderr=slave,
                                  cwd=root, env=env_case) as process:
                os.close(slave)
                try:
                    deadline = time.monotonic() + 15
                    while output.find(marker) < 0 and time.monotonic() < deadline:
                        if select.select([master], [], [], 0.1)[0]:
                            try:
                                output.extend(os.read(master, 65536))
                            except OSError as exc:
                                if exc.errno == errno.EIO:
                                    break
                                raise
                    assert output.find(marker) >= 0, output[-2000:].decode(errors='replace')
                    if cancel_replay or fold:
                        def pump_until(predicate, seconds):
                            deadline = time.monotonic() + seconds
                            while not predicate() and time.monotonic() < deadline:
                                if select.select([master], [], [], 0.06)[0]:
                                    output.extend(os.read(master, 65536))
                            assert predicate(), output[-1600:]

                        log = root / 'events.jsonl'
                        pump_until(lambda: b'"event":"card-invalidate"' in log.read_bytes(), 3)
                        if fold:
                            def partial_callbacks():
                                return [e for e in map(json.loads, log.read_text().splitlines()) if e['event'] == 'callback' and e['partial']]

                            start = len(partial_callbacks())
                            os.write(master, b'\x0f')
                            pump_until(lambda: any(e['expanded'] for e in partial_callbacks()[start:]), 1)
                            again = len(partial_callbacks())
                            os.write(master, b'\x0f')
                            pump_until(lambda: any(not e['expanded'] for e in partial_callbacks()[again:]), 1)
                            pump_until(lambda: b'BASH_VIEWPORT_DONE' in output, 6)
                            return bytes(output), 0
                        os.write(master, b'\x1b')
                        pump_until(lambda: b'"event":"execution-end"' in log.read_bytes(), 2)
                        idle_seconds = float(os.environ.get('PI_F4_IDLE_SECONDS', '0.5'))
                        settled = time.monotonic() + idle_seconds
                        pump_until(lambda: time.monotonic() >= settled, idle_seconds + 1)
                        os.write(master, b'/reload\r')
                        pump_until(lambda: b'Reloaded keybindings, extensions' in output, 5)
                        reloaded = time.monotonic() + 0.4
                        pump_until(lambda: time.monotonic() >= reloaded, 1)
                        if os.environ.get('PI_F4_TREE') == '1':
                            os.write(master, b'/tree\r')
                            time.sleep(0.25)
                            os.write(master, b'\x1b[A\r')
                            pump_until(lambda: b'Summarize branch?' in output, 3)
                            os.write(master, b'\r')
                            pump_until(lambda: b'Navigated to selected point' in output, 3)
                            until = time.monotonic() + 0.5
                            pump_until(lambda: time.monotonic() >= until, 1)
                        return bytes(output), 0
                    if resize is not None:
                        resize_start = len(output)
                        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack('HHHH', rows, resize, 0, 0))
                        if transition:
                            process.send_signal(signal.SIGWINCH)
                            deadline = time.monotonic() + 8
                            while b'BASH_VIEWPORT_DONE' not in output and time.monotonic() < deadline:
                                if select.select([master], [], [], 0.1)[0]:
                                    output.extend(os.read(master, 65536))
                            assert b'BASH_VIEWPORT_DONE' in output, output[-1500:]
                            return bytes(output), resize_start
                        time.sleep(0.4)
                        os.write(master, b'\x0f')
                        time.sleep(0.3)
                        os.write(master, b'\x0f')
                        deadline = time.monotonic() + 5
                        while b'Bash' not in output[resize_start:] and time.monotonic() < deadline:
                            if select.select([master], [], [], 0.1)[0]:
                                try:
                                    output.extend(os.read(master, 65536))
                                except OSError:
                                    break
                        while select.select([master], [], [], 0.1)[0]:
                            try:
                                output.extend(os.read(master, 65536))
                            except OSError:
                                break
                finally:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=5)
        finally:
            os.close(master)
        result = bytes(output)
        return (result, resize_start if resize is not None else 0)

    if fold:
        run('fold', b'Output')
        events = list(map(json.loads, (root / 'events.jsonl').read_text().splitlines()))
        enlarged = {e['generation'] for e in events if e['event'] == 'callback' and e['partial'] and e['expanded']}
        expanded = [e['height'] for e in events if e['event'] == 'frame' and e['partial'] and e['generation'] in enlarged]
        collapsed = [e['height'] for e in events if e['event'] == 'frame' and e['partial'] and e['generation'] not in enlarged]
        assert expanded and collapsed and max(expanded) > max(collapsed), (expanded, collapsed)
        assert any(e['event'] == 'frame' and not e['partial'] and any('✓' in row for row in e['rows']) for e in events)
        print(json.dumps({'host': version, 'collapsedRows': max(collapsed), 'expandedRows': max(expanded)}))
        raise SystemExit(0)

    if cancel_replay:
        run('cancel', b'quiet-start-0')
        live = [json.loads(line) for line in (root / 'events.jsonl').read_text().splitlines()]
        ended_at = next(i for i, e in enumerate(live) if e['event'] == 'execution-end')
        assert any(e['event'] == 'card-invalidate' for e in live[:ended_at])
        assert not any(e['event'] in ('animation-tick', 'card-invalidate', 'execution-start') for e in live[ended_at + 1:])
        assert any(e['event'] == 'animation-timer-stop' for e in live)
        assert any(e['event'] == 'frame' and not e['partial'] and e['error'] for e in live)
        assert any(row.get('message', {}).get('role') == 'toolResult'
                   for row in map(json.loads, session.read_text().splitlines()))
        replay_log = root / 'replay.jsonl'
        replay = capture_tui([pi, '--offline', '--no-approve', '--no-mcp', '-nc', *session_arg,
                              '-e', str(provider), '--model', provider_model, '--tools', 'bash'],
                             dict(env, PI_BASH_INVALIDATE_PROBE=probe_mode, PI_TOOL_UI_PROBE_LOG=str(replay_log)),
                             root, b'quiet-start-0', b'quiet-start-0', rows=60, cols=100)
        assert b'quiet-start-0' in replay
        history = [json.loads(line) for line in replay_log.read_text().splitlines()]
        assert any(e['event'] == 'frame' and not e['partial'] and e['error'] and e['rows'] for e in history)
        assert not any(e['event'] in ('animation-timer', 'animation-tick', 'card-invalidate', 'execution-start') for e in history)
        print(json.dumps({'host': version, 'cancelledByEscape': True, 'reloadStatic': True,
                          'idleSeconds': float(os.environ.get('PI_F4_IDLE_SECONDS', '0.5')),
                          'treeNavigation': os.environ.get('PI_F4_TREE') == '1',
                          'staticErrorHistory': True, 'lateTicks': 0, 'replayTicks': 0}))
        raise SystemExit(0)

    if transition:
        wire, offset = run('transition', b'STREAM_FIRST', resize=60)
        events = [json.loads(line) for line in (root / 'events.jsonl').read_text().splitlines()]
        frames = [e for e in events if e['event'] == 'frame']
        assert any(e['partial'] and e['width'] == 100 and any('STREAM_FIRST' in row for row in e['rows']) for e in frames)
        second = [e for e in frames if e['partial'] and e['width'] == 60 and
                  any('STREAM_SECOND' in row for row in e['rows']) and
                  not any('FORCE_FALLBACK' in row for row in e['rows'])]
        assert second and all(any(g in e['rows'][-1] for g in '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏') for e in second), sorted({e['width'] for e in frames})
        assert b'STREAM_SECOND' in wire[offset:] and b'FORCE_FALLBACK' in wire[offset:]
        failure = next(e for e in events if e['event'] == 'forced-fallback')
        recovery = next(e for e in frames if any('STREAM_RECOVER' in row for row in e['rows']))
        assert failure['width'] == 58 and recovery['width'] == 60 and recovery['partial'], (failure, recovery)
        animations = [e['elapsedMs'] for e in events if e['event'] == 'card-invalidate']
        assert any(t < failure['elapsedMs'] for t in animations)
        recovery_started = min(e['elapsedMs'] for e in events if e['event'] == 'callback' and
                               e['generation'] == recovery['generation'])
        assert not any(failure['elapsedMs'] < t < recovery_started for t in animations), (
            failure['elapsedMs'], recovery_started, animations)
        assert any(t > recovery['elapsedMs'] for t in animations)
        final = next(e for e in reversed(frames) if not e['partial'] and e['rows'])
        assert final['width'] == 60 and any('STREAM_RECOVER' in row for row in final['rows'])
        assert not any(glyph in row for glyph in '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏' for row in final['rows'])
        print(json.dumps({'host': version, 'resize': [100, 60], 'fallbackFrameWidth': failure['width'],
                          'animationsBeforeFallback': sum(t < failure['elapsedMs'] for t in animations),
                          'animationsDuringFallback': 0,
                          'animationsAfterRecovery': sum(t > recovery['elapsedMs'] for t in animations)}))
        raise SystemExit(0)

    resize_output, resize_start = run('success', b'BASH_DONE', resize=60)
    assert ("─" * 60).encode() in resize_output[resize_start:], resize_output[resize_start:][-400:]

    narrow_output = capture_tui([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
                                 '-e', str(provider), '--model', 'tool-ui-probe/local', '--tools', 'bash',
                                 'Run the local bash'], dict(env, PI_BASH_CASE='success'), root,
                                b'BASH_DONE', b'BASH_DONE', rows=60, cols=60)
    narrow = feed(narrow_output, 60)
    borders = [line.lstrip() for line in narrow if 'Bash' in line and '╭' in line]
    assert borders and borders[-1].startswith('╭') and borders[-1].endswith('╮') and len(borders[-1]) <= 60, borders[-3:]

    stream_output, _ = run('stream', '●'.encode())
    stream_lines = feed(stream_output, 100)
    assert any('Bash' in line and '●' in line and '✓' not in line for line in stream_lines), stream_lines[-20:]

    evidence = repo / 'docs/evidence/bash-resize-stream.json'
    evidence.write_text(json.dumps({
        'pi_version': version,
        'resize_100_to_60': True,
        'stream_running_frame': True,
    }, ensure_ascii=False, indent=2) + '\n')
    print('Bash resize 100→60 重绘无溢出；流式帧显示 running 状态')
