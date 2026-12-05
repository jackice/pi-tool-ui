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
provider = repo / 'tests/pty/card-layout-fallback-provider.ts'
hashline = Path.home() / '.pi/agent/npm/node_modules/@jackice/hashline'

with tempfile.TemporaryDirectory(prefix='pi-card-fallback-') as directory:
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
    log = root / 'events.jsonl'
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log))
    screen_bytes = capture_tui(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
         '-e', str(observer), '-e', str(repo), '-e', str(provider),
         '--model', 'card-layout-fallback/local', '--tools', 'read,hashline', 'Run the fallback fixture'],
        env, root, b'FALLBACK_DONE', b'FALLBACK_DONE', rows=80, cols=100)
    events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    assert any(item['event'] == 'fault-hashline-details' for item in events), events
    original = [item for item in events if item['event'] == 'resolver-original' and item['tool'] == 'hashline']
    effective = [item for item in events if item['event'] == 'resolver-effective' and item['tool'] == 'hashline']
    assert original and original[0]['originalShell'] in ('default', 'self'), (original, effective)
    assert effective and effective[0]['effectiveShell'] == 'self', effective
    assert original and original[0]['originalShell'] in ('default', 'self'), (original, effective)
    assert effective and effective[0]['effectiveShell'] == 'self', effective
    call_renders = [item for item in events if item['event'] == 'render-call' and item['tool'] == 'hashline']
    result_renders = [item for item in events if item['event'] == 'render-result' and item['tool'] == 'hashline']
    assert call_renders and max(item['rows'] for item in call_renders) >= 4, call_renders
    assert result_renders and all(item['rows'] == 0 for item in result_renders), result_renders

    screen = [line.replace(str(root), '<ROOT>') for line in render(screen_bytes, columns=100, lines=80)]
    text = '\n'.join(screen)
    Path('/tmp/fallback-screen.txt').write_text(text)
    assert 'FALLBACK_DONE' in text, text[-1000:]
    assert 'hashline' in text, text[-1500:]
    assert '已更新' in text, text[-1500:]
    report = {
        'schemaVersion': 1,
        'host': version,
        'originalShell': original[0]['originalShell'] if original else 'unknown',
        'effectiveShell': effective[0]['effectiveShell'],
        'callRows': [item['rows'] for item in call_renders],
        'resultRows': [item['rows'] for item in result_renders],
        'screen': screen,
    }
    (repo / f'docs/evidence/card-layout/group-fallback-{version}.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'host': version, 'original': original[0]['originalShell'],
                      'effective': effective[0]['effectiveShell'],
                      'callRows': report['callRows'], 'resultRows': report['resultRows']}, ensure_ascii=False))
print('CARD_LAYOUT_GROUP_FALLBACK_PASS')
