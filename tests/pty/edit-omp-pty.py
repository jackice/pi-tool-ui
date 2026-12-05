import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from screen import extract_card, render
from terminal import capture_tui

pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要显式 PI_BIN'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
expected = os.environ.get('PI_EXPECT_VERSION')
assert expected is None or version == expected, (version, expected)
assert version in ('1.7.0', '1.8.0'), f'不支持的 Pi 版本: {version}'
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'

with tempfile.TemporaryDirectory(prefix='pi-tool-ui-editomp-') as directory:
    root = Path(directory)
    (root / 'notes.txt').write_text('alpha\nbeta\ngamma\n')
    agent = root / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(repo)],
        'toolUi': {'enabled': True, 'tools': {'edit': {'enabled': True, 'layout': 'omp'}}},
    }))
    log = root / 'edit.jsonl'
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log))
    screen = capture_tui([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
                          '-e', str(repo / 'tests/pty/edit-provider.ts'), '--model', 'tool-ui-probe/local',
                          '--tools', 'edit', 'Run the local edit'], env, root, b'BASELINE_DONE', b'BASELINE_DONE', rows=40)
    text = '\n'.join(render(screen))
    try:
        card = '\n'.join(extract_card(screen, root))
    except (ValueError, StopIteration):
        card = text
    assert 'notes.txt' in card, card
    assert '+1 -1' in card, card
    assert 'beta2' in card, card
    assert card.count('notes.txt') == 1, card
    assert 'BASELINE_DONE' in text, text[-300:]
    print(json.dumps({'path_once': card.count('notes.txt') == 1, 'stats': '+1 -1' in card, 'diff': 'beta2' in card}, ensure_ascii=False))
