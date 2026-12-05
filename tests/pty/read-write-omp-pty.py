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
repo = Path(__file__).resolve().parents[3] / 'pi-tool-ui'

with tempfile.TemporaryDirectory(prefix='pi-tool-ui-rwomp-') as directory:
    root = Path(directory)
    (root / 'long.txt').write_text('\n'.join(f'line {index}' for index in range(1, 31)) + '\n')
    agent = root / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(repo)],
        'toolUi': {'enabled': True, 'tools': {
            'read': {'enabled': True, 'layout': 'omp'},
            'write': {'enabled': True, 'layout': 'omp'},
        }},
    }))

    def run(case, tool, provider, env_extra, done):
        log = root / f'{tool}.jsonl'
        env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
                   PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log), **env_extra)
        screen = capture_tui([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
                              '-e', str(repo / provider), '--model', 'tool-ui-probe/local', '--tools', tool, f'Run {tool}'],
                             env, root, done, done, rows=40)
        text = '\n'.join(render(screen))
        try:
            card = '\n'.join(extract_card(screen, root))
        except (ValueError, StopIteration):
            card = text
        return card, text

    read_card, _ = run('range', 'read', 'tests/pty/read-cases-provider.ts',
                       {'PI_TOOL_UI_READ_CASE': 'range', 'PI_READ_CASE_PROBE_RENDER': '0'}, b'READ_CASE_DONE')
    assert 'long.txt' in read_card, read_card
    assert read_card.count('long.txt') == 1, read_card
    assert 'requested @5 +3' in read_card, read_card
    assert 'line 5' in read_card, read_card

    write_card, _ = run('success', 'write', 'tests/pty/write-cases-provider.ts',
                        {'PI_WRITE_CASE': 'success', 'PI_TOOL_UI_PROBE_RENDER': '0'}, b'WRITE_DONE')
    assert 'out.txt' in write_card, write_card
    assert write_card.count('out.txt') == 1, write_card
    assert '2 lines' in write_card, write_card
    assert 'alpha' in write_card and 'beta' in write_card, write_card

    print(json.dumps({
        'read': {'path_once': read_card.count('long.txt') == 1, 'requested': 'requested @5 +3' in read_card},
        'write': {'path_once': write_card.count('out.txt') == 1, 'lines': '2 lines' in write_card},
    }, ensure_ascii=False))
