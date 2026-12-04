import json
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess
import tempfile
import time

import fcntl
import termios



pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要 Pi 1.6+'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
assert tuple(int(part) for part in version.split('.')[:2]) >= (1, 6), version
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
provider = repo / 'tests/pty/card-first-provider.ts'


def capture_until(command, env, work: Path, marker: bytes, width: int, timeout: float = 300) -> bytes:
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 60, width, 0, 0))
    process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, cwd=work, env=env)
    os.close(slave)
    output = bytearray()
    try:
        deadline = time.monotonic() + timeout
        while marker not in output and time.monotonic() < deadline:
            if select.select([master], [], [], 0.2)[0]:
                try:
                    output.extend(os.read(master, 65536))
                except OSError:
                    break
        assert marker in output, output[-3000:].decode(errors='replace')
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)
    return bytes(output)


def settings(agent: Path, tools: tuple[str, ...]) -> None:
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(repo)],
        'toolUi': {
            'enabled': True,
            'tools': {tool: {'enabled': True, 'layout': 'omp', 'cardFirst': True} for tool in tools},
        },
    }))


def run(root: Path, name: str, tool: str, width: int, calls: int = 1) -> dict:
    work = root / name
    work.mkdir()
    agent = work / 'agent'
    agent.mkdir()
    settings(agent, ('write', 'bash') if tool == 'multi' else (tool,))
    session = work / 'session.jsonl'
    log = work / 'events.jsonl'
    env = dict(
        PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log), PI_CF_TOOL=tool,
        PI_CF_FAST='1', PI_CF_CALLS=str(calls),
    )
    output = capture_until(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--session', str(session),
         '-e', str(provider), '--model', 'tool-ui-card-first/local',
         '--tools', 'write,bash' if tool == 'multi' else tool, 'Run the card first'],
        env, work, b'CARD_FIRST_DONE', width,
    )
    events = [json.loads(line) for line in log.read_text().splitlines()]
    return {
        'work': work,
        'session': session,
        'frames': [item for item in events if item.get('event') == 'frame' and item.get('width') == width],
        'screen': output.decode(errors='replace'),
    }


def replay(root: Path, name: str, session: Path, width: int = 80) -> dict:
    work = root / name
    work.mkdir()
    agent = work / 'agent'
    agent.mkdir()
    settings(agent, ('write', 'bash'))
    log = work / 'events.jsonl'
    env = dict(
        PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log), PI_CF_TOOL='multi',
        PI_CF_FAST='1', PI_CF_CALLS='1',
    )
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 60, width, 0, 0))
    process = subprocess.Popen(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--session', str(session),
         '-e', str(provider), '--model', 'tool-ui-card-first/local'],
        stdin=slave, stdout=slave, stderr=slave, cwd=work, env=env,
    )
    os.close(slave)
    output = bytearray()
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.02)[0]:
                output.extend(os.read(master, 65536))
                if b'ctrl+o' in output.lower():
                    break
        time.sleep(1)
        while select.select([master], [], [], 0)[0]:
            output.extend(os.read(master, 65536))
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)
    events = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return {'frames': [item for item in events if item.get('event') == 'frame' and item.get('width') == width]}


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-card-first-regression-') as directory:
    root = Path(directory)
    report = {'pi_version': version, 'multi': {}, 'history': {}}

    for width, repeats, calls in ((40, 1, 20), (80, 1, 100), (120, 1, 20)):
        entries = []
        for repeat in range(repeats):
            result = run(root, f'multi-{width}-{repeat}', 'multi', width, calls=calls)
            frames = [frame for frame in result['frames'] if frame['height'] > 0]
            assert frames, '多调用缺少可见帧'
            assert all(frame['box'] for frame in frames), (width, '多调用出现非卡片帧')
            assert all(not frame['bare'] for frame in frames), (width, '多调用出现裸帧')
            finals = {}
            for index, frame in enumerate(result['frames']):
                if frame['slot'] == 'result' and frame['phase'] == 'final' and frame['height'] > 0:
                    finals[frame['callId']] = index
            assert len(finals) == calls, (width, len(finals), calls)
            for index, frame in enumerate(result['frames']):
                if frame['slot'] == 'call' and frame['height'] > 0 and frame['callId'] in finals:
                    assert index < finals[frame['callId']], (width, frame['callId'], 'final 后 Call 复活')
            cycles = {}
            for frame in result['frames']:
                cycles.setdefault(frame['cycle'], []).append(frame)
            first_visible = min((key for key, group in cycles.items() if any(item['height'] > 0 for item in group)), default=None)
            assert first_visible is not None, '缺少可见周期'
            for key, group in cycles.items():
                visible_slots = {item['slot'] for item in group if item['height'] > 0}
                assert len(visible_slots) <= 1, (width, key, '同周期两个 Slot 同时可见', visible_slots)
                if key >= first_visible:
                    assert visible_slots, (width, key, '同周期全部隐藏')
            entries.append({'frames': len(frames), 'finals': len(finals)})
        report['multi'][str(width)] = entries

    single = run(root, 'history-source', 'write', 80)
    history = replay(root, 'history-replay', single['session'], 80)
    visible = [frame for frame in history['frames'] if frame['height'] > 0]
    assert visible, '历史回放未渲染工具卡片'
    assert all(frame['box'] for frame in visible), '历史回放出现非卡片帧'
    assert all(not frame['bare'] for frame in visible), '历史回放出现裸帧'
    report['history'] = {'frames': len(visible), 'box': True, 'bare': 0}

    report['passed'] = True
    out = repo / 'docs/evidence/card-first-regression.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
