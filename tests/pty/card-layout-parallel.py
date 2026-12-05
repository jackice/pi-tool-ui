import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from screen import render
from terminal import capture_tui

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
MARKERS = {
    'read': '1:alpha',
    'bash': 'CARD_LAYOUT_BASH',
    'write': 'hello',
    'edit': 'notes.txt',
    'hashline': 'Edit · anchor.txt',
}
EVIDENCE = repo / 'docs/evidence/card-layout'


def install_hashline(agent: Path) -> None:
    shutil.copytree(hashline, agent / 'extensions/hashline')
    for native in ('pi-utils', 'pi-natives', 'pi-natives-darwin-arm64'):
        shutil.copytree(Path.home() / f'.pi/agent/npm/node_modules/@oh-my-pi/{native}',
                        agent / f'node_modules/@oh-my-pi/{native}')


def run_case(pad: int, width: int = 120) -> dict:
    with tempfile.TemporaryDirectory(prefix='pi-card-parallel-') as directory:
        root = Path(directory)
        for name in ('anchor.txt', 'notes.txt'):
            (root / name).write_text('alpha\nbeta\ngamma\n')
        agent = root / 'agent'
        agent.mkdir()
        install_hashline(agent)
        (agent / 'settings.json').write_text(json.dumps({
            'outputPad': pad,
            'toolUi': {'enabled': True, 'tools': {tool: {'enabled': True, 'layout': 'omp'} for tool in TOOLS}},
        }))
        log = root / 'events.jsonl'
        env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
                   PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log),
                   PI_CARD_LAYOUT_PARALLEL='1')
        screen_bytes = capture_tui(
            [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
             '-e', str(observer), '-e', str(repo), '-e', str(provider),
             '--model', 'card-layout-probe/local', '--tools', ','.join(TOOLS), 'Run the parallel fixture'],
            env, root, b'CARD_LAYOUT_DONE', b'CARD_LAYOUT_DONE', rows=120, cols=width)
        events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
        calls = [item for item in events if item['event'] == 'tool-call']
        assert len(calls) == 5, calls
        assert {item['tool'] for item in calls} == set(TOOLS), calls
        assert (root / 'written.txt').read_text() == 'hello\nworld\n'
        assert 'beta2' in (root / 'notes.txt').read_text()
        assert 'beta2' in (root / 'anchor.txt').read_text()

        screen = [line.replace(str(root), '<ROOT>') for line in render(screen_bytes, columns=width, lines=120)]
        starts = [index for index, line in enumerate(screen) if '╭' in line and '╮' in line]
        assert len(starts) == 5, (starts, '\n'.join(screen))
        inset = min(pad, (width - 1) // 2)
        regions = []
        for position, start in enumerate(starts):
            end = starts[position + 1] if position + 1 < len(starts) else len(screen)
            frame = screen[start]
            left = frame.index('╭')
            right = frame.rindex('╮')
            assert (left, right) == (inset, width - inset - 1), (pad, left, right, frame)
            regions.append('\n'.join(screen[start:end]))
        for tool in TOOLS:
            count = sum(1 for region in regions if MARKERS[tool] in region)
            assert count == 1, (tool, count, regions)

        report = {
            'schemaVersion': 1,
            'host': version,
            'piBinarySha256': hashlib.sha256(Path(pi).resolve().read_bytes()).hexdigest(),
            'width': width,
            'outputPad': pad,
            'toolCallIds': [item['toolCallId'] for item in calls],
            'frames': {'left': inset, 'right': width - inset - 1, 'count': len(starts)},
            'files': {'written': 'hello\\nworld\\n', 'notes': 'beta2', 'anchor': 'beta2'},
            'screen': screen,
        }
        (EVIDENCE / f'parallel-{version}-p{pad}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        return report


for pad in (0, 1):
    report = run_case(pad)
    print(json.dumps({'host': report['host'], 'pad': pad, 'frames': report['frames'],
                      'ids': report['toolCallIds']}, ensure_ascii=False))
print('CARD_LAYOUT_PARALLEL_PASS')
