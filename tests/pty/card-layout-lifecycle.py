import errno
import fcntl
import hashlib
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

from screen import render

pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要显式 PI_BIN'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
expected = os.environ.get('PI_EXPECT_VERSION')
assert expected is None or version == expected, (version, expected)

workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
observer = repo / 'tests/pty/card-layout-observer.ts'
provider = repo / 'tests/pty/card-layout-provider.ts'
hashline = Path.home() / '.pi/agent/npm/node_modules/@jackice/hashline'
TOOLS = ('read', 'bash', 'write', 'edit', 'hashline')


def install_hashline(agent: Path) -> None:
    shutil.copytree(hashline, agent / 'extensions/hashline')
    for native in ('pi-utils', 'pi-natives', 'pi-natives-darwin-arm64'):
        shutil.copytree(Path.home() / f'.pi/agent/npm/node_modules/@oh-my-pi/{native}',
                        agent / f'node_modules/@oh-my-pi/{native}')


def spawn(command, root: Path, env: dict, cols=100, rows=80):
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
    process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, cwd=root, env=env)
    os.close(slave)
    return process, master, bytearray()


def receive(output: bytearray, master: int, marker: bytes, start: int = 0, timeout: float = 30) -> int:
    deadline = time.monotonic() + timeout
    while output.find(marker, start) < 0 and time.monotonic() < deadline:
        if select.select([master], [], [], 0.2)[0]:
            try:
                output.extend(os.read(master, 65536))
            except OSError as error:
                if error.errno == errno.EIO:
                    break
                raise
    assert output.find(marker, start) >= 0, output[-3000:].decode(errors='replace')
    return output.find(marker, start)


def snapshot(output: bytearray, master: int, cols=100, rows=80) -> list[str]:
    time.sleep(0.3)
    deadline = time.monotonic() + 0.5
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        if not select.select([master], [], [], max(0.0, remaining))[0]:
            break
        try:
            output.extend(os.read(master, 65536))
        except OSError:
            break
    return [line.replace(str(root_placeholder()), '<ROOT>') for line in render(bytes(output), columns=cols, lines=rows)]


def root_placeholder() -> str:
    return os.environ.get('_JOINT_ROOT', '')


with tempfile.TemporaryDirectory(prefix='pi-card-lifecycle-') as directory:
    root = Path(directory)
    os.environ['_JOINT_ROOT'] = str(root)
    (root / 'anchor.txt').write_text('alpha\nbeta\ngamma\n')
    (root / 'notes.txt').write_text('alpha\nbeta\ngamma\n')
    agent = root / 'agent'
    agent.mkdir()
    install_hashline(agent)
    (agent / 'settings.json').write_text(json.dumps({
        'outputPad': 1,
        'toolUi': {'enabled': True, 'tools': {tool: {'enabled': True, 'layout': 'omp'} for tool in TOOLS}},
    }))
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(root / 'events.jsonl'))
    session = root / 'session.jsonl'
    command = [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--session-id', 'a10-lifecycle',
               '-e', str(observer), '-e', str(repo), '-e', str(provider),
               '--model', 'card-layout-probe/local', '--tools', ','.join(TOOLS), 'Run the card layout fixture']
    mode = os.environ.get('PI_LIFECYCLE_MODE', 'replay')
    tarball = Path(os.environ.get('PI_TOOL_UI_TARBALL', str(repo / 'docs/evidence/card-layout/artifacts/jackice-pi-tool-ui-1.2.8.tgz')))
    tarball_sha = hashlib.sha256(tarball.read_bytes()).hexdigest() if tarball.exists() else None
    process, master, output = spawn(command, root, env)
    try:
        print('waiting phase1', flush=True)
        receive(output, master, b'CARD_LAYOUT_DONE')
        before_new = snapshot(output, master)
        text_before = '\n'.join(before_new)
        for marker in ('Read · anchor.txt', 'Write · written.txt', 'Edit · notes.txt', 'Edit · anchor.txt', 'CARD_LAYOUT_BASH'):
            assert marker in text_before, (marker, text_before[-1200:])
        if mode == 'new':
            os.write(master, b'/new\r')
            time.sleep(2.5)
            after_new = snapshot(output, master)
            text_after_new = '\n'.join(after_new)
            for marker in ('Read · anchor.txt', 'Write · written.txt', 'Edit · notes.txt', 'Edit · anchor.txt', 'CARD_LAYOUT_BASH'):
                assert marker not in text_after_new, (marker, text_after_new[-1200:])
            (repo / f'docs/evidence/card-layout/lifecycle-{version}.json').write_text(json.dumps({
                'schemaVersion': 1, 'host': version, 'newCleared': True, 'tarballSha256': tarball_sha,
                'beforeNew': before_new, 'afterNew': after_new,
            }, ensure_ascii=False, indent=2) + '\n')
            print(json.dumps({'host': version, 'newCleared': True}))
            raise SystemExit(0)
        os.write(master, b'/exit\r')
        time.sleep(1.0)
        if process.poll() is None:
            os.write(master, b'\x04')
            time.sleep(0.5)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)

    replay_env = dict(env, PI_TOOL_UI_PROBE_LOG=str(root / 'replay-events.jsonl'))
    replay_command = [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--continue',
                      '-e', str(observer), '-e', str(repo), '-e', str(provider),
                      '--model', 'card-layout-probe/local', '--tools', ','.join(TOOLS)]
    process, master, replay_output = spawn(replay_command, root, replay_env)
    try:
        time.sleep(4)
        replay = snapshot(replay_output, master)
        text_replay = '\n'.join(replay)
        replay_restored = all(marker in text_replay for marker in ('Read · anchor.txt', 'Write · written.txt', 'Edit · notes.txt', 'Edit · anchor.txt'))
        assert replay_restored, text_replay[-2000:]
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)

    report = {'schemaVersion': 1, 'host': version, 'replayRestored': replay_restored, 'tarballSha256': tarball_sha, 'beforeNew': before_new, 'replay': replay}
    (repo / f'docs/evidence/card-layout/lifecycle-replay-{version}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'host': version, 'replayRestored': replay_restored}))
print('CARD_LAYOUT_LIFECYCLE_PASS')
