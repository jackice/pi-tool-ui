import errno
import fcntl
import json
import os
from pathlib import Path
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
assert version in ('1.7.0', '1.8.0'), version

workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
observer = repo / 'tests/pty/card-layout-observer.ts'
provider = repo / 'tests/pty/card-layout-pad-provider.ts'
cols = int(os.environ.get('PI_CARD_LAYOUT_WIDTH', '100'))
rows = int(os.environ.get('PI_CARD_LAYOUT_ROWS', '80'))


def write_settings(agent: Path, pad: int) -> None:
    (agent / 'settings.json').write_text(json.dumps({
        'outputPad': pad,
        'toolUi': {'enabled': True, 'tools': {'bash': {'enabled': True, 'layout': 'omp'}}},
    }))


with tempfile.TemporaryDirectory(prefix='pi-card-layout-pad-') as directory:
    root = Path(directory)
    agent = root / 'agent'
    agent.mkdir()
    write_settings(agent, 0)
    log = root / 'events.jsonl'
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log))
    command = [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
               '-e', str(observer), '-e', str(repo), '-e', str(provider),
               '--model', 'card-layout-pad/local', '--tools', 'bash', 'phase 1']
    master, slave = __import__('pty').openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
    output = bytearray()
    process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, cwd=root, env=env)
    os.close(slave)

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
        assert output.find(marker, start) >= 0, output[-4000:].decode(errors='replace')
        return output.find(marker, start)

    stages = {}
    def snapshot(name: str) -> None:
        rows_now = render(bytes(output), columns=cols, lines=rows)
        starts_now = [index for index, line in enumerate(rows_now) if '╭' in line and '╮' in line]
        stages[name] = {
            'frames': [{'row': index, 'left': rows_now[index].index('╭'), 'right': rows_now[index].rindex('╮')}
                       for index in starts_now],
            'screen': [line.replace(str(root), '<ROOT>') for line in rows_now],
        }

    try:
        receive(b'PAD_PHASE_1_DONE')
        snapshot('phase1')
        write_settings(agent, 1)
        first = len(output)
        os.write(master, b'/reload\r')
        receive(b'Reloaded keybindings, extensions', first)
        second = len(output)
        os.write(master, b'phase 2\r')
        receive(b'PAD_PHASE_2_DONE', second)
        snapshot('phase2')
        write_settings(agent, 0)
        third = len(output)
        os.write(master, b'/reload\r')
        receive(b'Reloaded keybindings, extensions', third)
        fourth = len(output)
        os.write(master, b'phase 3\r')
        receive(b'PAD_PHASE_3_DONE', fourth)
        time.sleep(0.3)
        while select.select([master], [], [], 0.1)[0]:
            try:
                output.extend(os.read(master, 65536))
            except OSError as error:
                if error.errno == errno.EIO:
                    break
                raise
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)

        snapshot('phase3')
    events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    calls = [item for item in events if item['event'] == 'tool-call']
    assert [item['toolCallId'] for item in calls] == ['pad-1', 'pad-2', 'pad-3'], calls
    callbacks = [item for item in events if item['event'] == 'callback-call' and item['tool'] == 'bash']
    pads = [item['outputPad'] for item in callbacks]
    groups = [key for key, _ in __import__('itertools').groupby(pads)]
    assert groups == [0, 1, 0], pads
    renders = [item for item in events if item['event'] == 'render-result' and item['tool'] == 'bash']
    result_pads = [item['outputPad'] for item in renders]
    result_groups = [key for key, _ in __import__('itertools').groupby(result_pads)]
    assert result_groups == [0, 1, 0], renders

    screen = [line.replace(str(root), '<ROOT>') for line in render(bytes(output), columns=cols, lines=rows)]
    starts = [index for index, line in enumerate(screen) if '╭' in line and '╮' in line]
    frames = []
    for start in starts:
        frame = screen[start]
        frames.append({'row': start, 'left': frame.index('╭'), 'right': frame.rindex('╮')})

    evidence = repo / f'docs/evidence/card-layout/pad-dynamic-{version}.json'
    evidence.write_text(json.dumps({
        'schemaVersion': 1,
        'host': version,
        'piBinary': str(Path(pi).resolve()),
        'width': cols,
        'pads': pads,
        'resultPads': result_pads,
        'frames': frames,
        'stages': stages,
        'screen': screen,
        'events': events,
    }, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'host': version, 'pads': pads, 'frames': frames,
                      'stageFrames': {name: value['frames'] for name, value in stages.items()}}, ensure_ascii=False))
    print('CARD_LAYOUT_PAD_PASS')
