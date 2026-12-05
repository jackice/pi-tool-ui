import base64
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
provider = repo / 'tests/pty/card-layout-fault-provider.ts'
EVIDENCE = repo / 'docs/evidence/card-layout'
PIXEL = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')


def run_case(mode: str, pad: int) -> dict:
    with tempfile.TemporaryDirectory(prefix='pi-card-fault-') as directory:
        root = Path(directory)
        (root / 'pixel.png').write_bytes(PIXEL)
        agent = root / 'agent'
        agent.mkdir()
        (agent / 'settings.json').write_text(json.dumps({
            'outputPad': pad,
            'toolUi': {'enabled': True, 'tools': {'read': {'enabled': True, 'layout': 'omp'}}},
        }))
        log = root / 'events.jsonl'
        env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
                   PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log),
                   PI_CARD_LAYOUT_FAULT=mode)
        screen_bytes = capture_tui(
            [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
             '-e', str(observer), '-e', str(repo), '-e', str(provider),
             '--model', 'card-layout-fault/local', '--tools', 'read', 'Run the fault fixture'],
            env, root, b'FAULT_DONE', b'FAULT_DONE', rows=60, cols=100)
        events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
        assert any(item['event'] == 'fault-applied' and item['mode'] == mode for item in events), events
        calls = [item for item in events if item['event'] == 'tool-call']
        assert len(calls) == 1, calls
        assert any(item['event'] == 'render-result' and item['tool'] == 'read' for item in events), events
        screen = [line.replace(str(root), '<ROOT>') for line in render(screen_bytes, columns=100, lines=60)]
        text = '\n'.join(screen)
        assert 'Failed to load extension' not in text, text
        assert 'FAULT_DONE' in text, text[-1000:]
        assert 'pixel.png' in text, text[-1000:]
        return {
            'schemaVersion': 1,
            'host': version,
            'mode': mode,
            'outputPad': pad,
            'screenHasPixel': 'pixel.png' in text,
            'screen': screen,
            'events': events,
        }


for mode in ('missing-result', 'throw-result', 'empty-result'):
    report = run_case(mode, 1)
    (EVIDENCE / f'fault-{version}-{mode}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'host': version, 'mode': mode, 'text': [line for line in report['screen'] if 'pixel' in line or 'read' in line.lower()][:4]}, ensure_ascii=False))
print('CARD_LAYOUT_FAULT_PASS')
