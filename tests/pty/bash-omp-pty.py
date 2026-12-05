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
provider = repo / 'tests/pty/bash-cases-provider.ts'

with tempfile.TemporaryDirectory(prefix='pi-tool-ui-bashomp-') as directory:
    root = Path(directory)
    agent = root / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(repo)],
        'toolUi': {'enabled': True, 'tools': {'bash': {'enabled': True, 'layout': 'omp'}}},
    }))
    observed = {}
    for case in ('success', 'empty', 'error', 'rows20', 'stream'):
        log = root / f'{case}.jsonl'
        env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
                   PI_CODING_AGENT_DIR=str(agent), PI_BASH_CASE=case,
                   PI_TOOL_UI_PROBE_LOG=str(log), PI_TOOL_UI_PROBE_RENDER='0')
        screen = capture_tui([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
                              '-e', str(provider), '--model', 'tool-ui-probe/local', '--tools', 'bash',
                              'Run the local bash'], env, root, b'BASH_DONE', b'BASH_DONE',
                              key=b'\x0f' if case == 'rows20' else None, rows=60)
        text = '\n'.join(render(screen))
        try:
            card = '\n'.join(extract_card(screen, root))
        except (ValueError, StopIteration):
            card = text
        observed[case] = {'screen': screen, 'card': card, 'text': text}

    success = observed['success']['card']
    assert 'Bash' not in success, success
    assert "$ printf 'ok" in success, success
    assert '├─ Output ─' in success, success
    assert '✓' in success, success
    assert observed['success']['text'].count("printf 'ok") == 1, observed['success']['text'][-600:]

    # 宿主对空输出下发固定文本 "(no output)"，保持原样，不伪装成空。
    empty = observed['empty']['card']
    assert '$ true' in empty, empty
    assert '(no output)' in empty, empty
    assert '✓' in empty, empty

    assert '✗' in observed['error']['card'], observed['error']['card']
    print('ROWS20_TEXT_TAIL', observed['rows20']['text'][-500:])
    assert '20' in observed['rows20']['text'], observed['rows20']['text'][-500:]

    stream = observed['stream']['card']
    assert 'first' in stream and 'second' in stream, stream

    print(json.dumps({
        'cases': ['success', 'empty', 'error', 'rows20', 'stream'],
        'single_command': observed['success']['text'].count("printf 'ok") == 1,
        'no_title': 'Bash' not in success,
        'output_divider': '├─ Output ─' in success,
        'empty_host_sentinel': '(no output)' in empty,
        'stream': ['first' in stream, 'second' in stream],
    }, ensure_ascii=False))
