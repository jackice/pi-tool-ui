import errno
import fcntl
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
provider = repo / 'tests/pty/card-layout-fallback-provider.ts'
hashline = Path.home() / '.pi/agent/npm/node_modules/@jackice/hashline'

with tempfile.TemporaryDirectory(prefix='pi-card-mouse-') as directory:
    root = Path(directory)
    (root / 'notes.txt').write_text('alpha\nbeta\ngamma\n')
    agent = root / 'agent'
    agent.mkdir()
    shutil.copytree(hashline, agent / 'extensions/hashline')
    for native in ('pi-utils', 'pi-natives', 'pi-natives-darwin-arm64'):
        shutil.copytree(Path.home() / f'.pi/agent/npm/node_modules/@oh-my-pi/{native}',
                        agent / f'node_modules/@oh-my-pi/{native}')
    (agent / 'settings.json').write_text(json.dumps({
        'outputPad': 1,
        'toolUi': {'enabled': True, 'tools': {'edit': {'enabled': True, 'layout': 'omp'}, 'hashline': {'enabled': True, 'layout': 'omp'}}},
    }))
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(root / 'events.jsonl'))
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 80, 100, 0, 0))
    process = subprocess.Popen(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
         '-e', str(observer), '-e', str(repo), '-e', str(provider),
         '--model', 'card-layout-fallback/local', '--tools', 'read,hashline', 'Run the mouse fixture'],
        stdin=slave, stdout=slave, stderr=slave, cwd=root, env=env)
    os.close(slave)
    output = bytearray()

    def receive(marker: bytes, start: int = 0) -> int:
        deadline = time.monotonic() + 30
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

    def snapshot() -> list[str]:
        time.sleep(0.25)
        while select.select([master], [], [], 0)[0]:
            try:
                output.extend(os.read(master, 65536))
            except OSError:
                break
        return [line.replace(str(root), '<ROOT>') for line in render(bytes(output), columns=100, lines=80)]

    try:
        receive(b'FALLBACK_DONE')
        before = snapshot()
        rows = [line for line in before if line.strip() == 'hashline']
        assert rows, before[-1200:]
        call_row = next(index for index, line in enumerate(before) if line.strip() == 'hashline')
        padding_row = max(0, call_row - 1)
        # SGR mouse press: left button, x=1 (1-based, left padding), y=padding row.
        os.write(master, f'\x1b[<0;1;{padding_row + 1}M'.encode())
        after_padding = snapshot()
        # 内容点击仍允许宿主处理；只记录结果，不要求展开。
        os.write(master, f'\x1b[<0;5;{call_row + 1}M'.encode())
        after_content = snapshot()
        assert process.poll() is None or process.returncode == 0
        assert after_padding == before, (before[-800:], after_padding[-800:])
        report = {
            'schemaVersion': 1,
            'host': version,
            'paddingRow': padding_row,
            'callRow': call_row,
            'paddingScreenUnchanged': after_padding == before,
            'contentScreenChanged': after_content != before,
            'before': before,
            'afterPadding': after_padding,
            'afterContent': after_content,
        }
        (repo / f'docs/evidence/card-layout/mouse-{version}.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({'host': version, 'paddingUnchanged': report['paddingScreenUnchanged'],
                          'contentChanged': report['contentScreenChanged']}, ensure_ascii=False))
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)
print('CARD_LAYOUT_MOUSE_PASS')
