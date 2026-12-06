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
tool_entry = Path(os.environ.get('PI_TOOL_UI_ENTRY', str(repo)))
candidate_tarball = os.environ.get('PI_TOOL_UI_TARBALL')
candidate_sha = hashlib.sha256(Path(candidate_tarball).read_bytes()).hexdigest() if candidate_tarball else None
entry_file = tool_entry / 'dist/index.js' if tool_entry.is_dir() else tool_entry
entry_sha = hashlib.sha256(entry_file.read_bytes()).hexdigest() if entry_file.is_file() else None
provider = repo / 'tests/pty/card-layout-provider.ts'
observer = repo / 'tests/pty/card-layout-observer.ts'
hashline = Path.home() / '.pi/agent/npm/node_modules/@jackice/hashline'
assert hashline.is_dir(), f'缺少 hashline 扩展: {hashline}'

WIDTHS = [int(item) for item in os.environ.get('PI_CARD_LAYOUT_WIDTHS', '40,80,120,160,240').split(',')]
PADS = [int(item) for item in os.environ.get('PI_CARD_LAYOUT_PADS', '0,1').split(',')]
SCENARIOS = os.environ.get('PI_CARD_LAYOUT_SCENARIOS', 'real').split(',')
ROWS = int(os.environ.get('PI_CARD_LAYOUT_ROWS', '120'))
EVIDENCE = Path(os.environ.get('PI_CARD_LAYOUT_EVIDENCE', str(repo / 'docs/evidence/card-layout/runs')))
EVIDENCE.mkdir(parents=True, exist_ok=True)
TOOLS = ('read', 'bash', 'write', 'edit', 'hashline')
BODY_MARKERS = {
    'read': '1:alpha',
    'bash': 'CARD_LAYOUT_BASH',
    'write': 'hello',
    'edit': 'notes.txt',
    'hashline': 'anchor.txt',
}


def install_hashline(agent: Path) -> None:
    shutil.copytree(hashline, agent / 'extensions/hashline')
    for native in ('pi-utils', 'pi-natives', 'pi-natives-darwin-arm64'):
        shutil.copytree(Path.home() / f'.pi/agent/npm/node_modules/@oh-my-pi/{native}',
                        agent / f'node_modules/@oh-my-pi/{native}')


def normalise(value: object, root: Path) -> object:
    return json.loads(json.dumps(value, ensure_ascii=False).replace(str(root), '<ROOT>'))


def run_case(width: int, pad: int, scenario: str) -> dict:
    with tempfile.TemporaryDirectory(prefix='pi-card-layout-') as directory:
        root = Path(directory)
        (root / 'anchor.txt').write_text('alpha\nbeta\ngamma\n')
        (root / 'notes.txt').write_text('alpha\nbeta\ngamma\n')
        agent = root / 'agent'
        agent.mkdir()
        install_hashline(agent)
        settings = {
            'outputPad': pad,
            'toolUi': {
                'enabled': True,
                'tools': {tool: {'enabled': True, 'layout': 'omp'} for tool in TOOLS},
            },
        }
        if os.environ.get('PI_F4_LAYOUT') == '1':
            settings['toolUi']['tools']['bash']['runningAnimation'] = True
        (agent / 'settings.json').write_text(json.dumps(settings))
        log = root / 'events.jsonl'
        env = dict(
            PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
            PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log),
            PI_CARD_LAYOUT_FLIP='1' if scenario == 'flip' else '0',
        )
        screen_bytes = capture_tui(
            [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
             '-e', str(observer), '-e', str(tool_entry), '-e', str(provider), '--model', 'card-layout-probe/local',
             '--tools', ','.join(TOOLS), 'Run the card layout fixture'],
            env, root, b'CARD_LAYOUT_DONE', b'CARD_LAYOUT_DONE', rows=ROWS, cols=width,
        )
        events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
        screen = [line.replace(str(root), '<ROOT>') for line in render(screen_bytes, columns=width, lines=ROWS)]

        calls = [item for item in events if item['event'] == 'tool-call']
        assert len(calls) == len(TOOLS), calls
        assert {item['tool'] for item in calls} == set(TOOLS), calls
        for tool in TOOLS:
            original = [item for item in events if item['event'] == 'resolver-original' and item['tool'] == tool]
            assert len(original) == 1, (tool, original)
            resolved = [item for item in events if item['event'] == 'resolver-effective' and item['tool'] == tool]
            assert len(resolved) == 1, (tool, resolved)
            renders = [item for item in events if item['event'].startswith('render-') and item['tool'] == tool]
            assert any(item['event'] == 'render-call' for item in renders), (tool, renders)
            assert any(item['event'] == 'render-result' for item in renders), (tool, renders)
            assert all(item['outputPad'] == pad for item in renders), (tool, renders)
            callbacks = [item for item in events if item['event'].startswith('callback-') and item['tool'] == tool]
            assert callbacks and all(item['outputPad'] == pad for item in callbacks), (tool, callbacks)
            widths = {item['width'] for item in renders}
            assert len(widths) == 1, (tool, widths)

        starts = [index for index, line in enumerate(screen) if '╭' in line and '╮' in line]
        assert len(starts) == len(TOOLS), (starts, '\n'.join(screen))
        cards = {}
        for position, tool in enumerate(TOOLS):
            start = starts[position]
            end = starts[position + 1] if position + 1 < len(starts) else len(screen)
            frame = screen[start]
            left = frame.index('╭')
            right = frame.rindex('╮')
            region = '\n'.join(screen[start:end])
            cards[tool] = {'row': start, 'left': left, 'right': right,
                           'frame_width': right - left + 1,
                           'marker': BODY_MARKERS[tool] in region}
        (Path('/tmp/card-layout-screen.txt')).write_text('\n'.join(screen))
        inset = min(pad, (width - 1) // 2)
        expected = (inset, width - inset - 1)
        aligned = {tool: (card['left'], card['right']) == expected for tool, card in cards.items()}
        strict = os.environ.get('PI_CARD_LAYOUT_STRICT') == '1' and width - 2 * inset >= 40
        assert not strict or all(aligned.values()), (aligned, cards, expected)
        assert all(card['marker'] for card in cards.values()), (cards, '\n'.join(screen))

        report = {
            'schemaVersion': 1,
            'host': version,
            'piBinary': str(Path(pi).resolve()),
            'piBinarySha256': hashlib.sha256(Path(pi).resolve().read_bytes()).hexdigest(),
            'piTuiVersion': json.loads((Path(pi).resolve().parents[3] / 'pi-tui/package.json').read_text())['version'],
            'width': width,
            'outputPad': pad,
            'scenario': scenario,
            'toolEntry': str(tool_entry),
            'toolEntrySha256': entry_sha,
            'tarballSha256': candidate_sha,
            'rows': ROWS,
            'calls': [{'tool': item['tool'], 'toolCallId': item['toolCallId']} for item in calls],
            'original': {tool: next(item for item in events if item['event'] == 'resolver-original' and item['tool'] == tool)
                         for tool in TOOLS},
            'resolved': {tool: next(item for item in events if item['event'] == 'resolver-effective' and item['tool'] == tool)
                         for tool in TOOLS},
            'renderWidths': {tool: sorted({item['width'] for item in events
                                           if item['event'].startswith('render-') and item['tool'] == tool})
                             for tool in TOOLS},
            'renderRows': {tool: [{'slot': item['event'].split('-')[1], 'rows': item['rows'],
                                   'nonEmptyRows': item['nonEmptyRows'], 'renderIndex': item['renderIndex']}
                                  for item in events
                                  if item['event'].startswith('render-') and item['tool'] == tool]
                           for tool in TOOLS},
            'cards': cards,
            'expectedFrame': {'left': expected[0], 'right': expected[1], 'inset': inset},
            'aligned': aligned,
            'strict': strict,
            'screen': screen,
            'events': events,
        }
        name = f'{version}-w{width}-p{pad}-{scenario}.json'
        (EVIDENCE / name).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        return report


print(json.dumps({'host': version, 'widths': WIDTHS, 'pads': PADS, 'scenarios': SCENARIOS, 'rows': ROWS}))
for scenario in SCENARIOS:
    for pad in PADS:
        for width in WIDTHS:
            report = run_case(width, pad, scenario)
            print(json.dumps({
                'width': width, 'pad': pad, 'scenario': scenario,
                'renderWidths': report['renderWidths'],
                'cards': {tool: [card['left'], card['right'], card['frame_width']] for tool, card in report['cards'].items()},
                'aligned': report['aligned'],
            }, ensure_ascii=False))
print('CARD_LAYOUT_MATRIX_PASS')
