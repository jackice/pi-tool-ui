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
provider = repo / 'tests/pty/card-layout-click-provider.ts'
fault = repo / 'tests/pty/card-layout-owned-fault.ts'


def run_case(mode: str) -> dict:
    with tempfile.TemporaryDirectory(prefix=f'pi-click-{mode}-') as directory:
        root = Path(directory)
        agent = root / 'agent'
        agent.mkdir()
        settings: dict = {'outputPad': 1} if mode == 'group' else {}
        if mode == 'group':
            settings['toolUi'] = {'enabled': True, 'tools': {'bash': {'enabled': True, 'layout': 'omp'}}}
        (agent / 'settings.json').write_text(json.dumps(settings))
        env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
                   PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(root / 'events.jsonl'), PI_GROUP_DEBUG=os.environ.get('PI_GROUP_DEBUG', ''), PI_CARD_LAYOUT_OWNED_FAULT='bash' if mode == 'group' else '')
        command = [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session']
        if mode == 'group':
            command += ['-e', str(fault), '-e', str(repo)]
        command += ['-e', str(provider), '--model', 'card-layout-click/local', '--tools', 'bash', 'Run']
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 60, 100, 0, 0))
        process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, cwd=root, env=env)
        os.close(slave)
        output = bytearray()

        def receive(marker: bytes, start: int = 0) -> None:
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

        def snapshot() -> list[str]:
            time.sleep(0.3)
            while select.select([master], [], [], 0)[0]:
                try:
                    output.extend(os.read(master, 65536))
                except OSError:
                    break
            return [line.replace(str(root), '<ROOT>') for line in render(bytes(output), columns=100, lines=60)]

        try:
            receive(b'CLICK_DONE')
            before = snapshot()
            before_text = '\n'.join(before)
            assert 'LINE_56' in before_text, before_text
            assert 'LINE_01' not in before_text, before_text
            row = next(index for index, line in enumerate(before) if 'LINE_56' in line)
            column = max(0, before[row].index('LINE_56'))
            event = f'\x1b[<0;{column + 1};{row + 1}'.encode()
            os.write(master, event + b'M')
            time.sleep(0.05)
            os.write(master, event + b'm')
            after = snapshot()
            after_text = '\n'.join(after)
            expanded = after_text.count('LINE_') > 10
            return {'mode': mode, 'expanded': expanded, 'before': before, 'after': after}
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            os.close(master)


native = run_case('native')
group = run_case('group')
Path('/tmp/click-group-after.txt').write_text('\n'.join(group['after']))
Path('/tmp/click-native-after.txt').write_text('\n'.join(native['after']))
assert group['expanded'] is True, ('group must expand locally', group['expanded'])
assert native['expanded'] is True, ('native click should expand', native['expanded'])
report = {
    'schemaVersion': 1,
    'host': version,
    'nativeExpanded': native['expanded'],
    'groupExpanded': group['expanded'],
    'native': native,
    'group': group,
}
(repo / f'docs/evidence/card-layout/click-compare-{version}.json').write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'host': version, 'native': native['expanded'], 'group': group['expanded']}, ensure_ascii=False))
print('CARD_LAYOUT_CLICK_COMPARE_PASS')
