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
fault = repo / 'tests/pty/card-layout-owned-fault.ts'
provider = repo / 'tests/pty/card-layout-provider.ts'
hashline = Path.home() / '.pi/agent/npm/node_modules/@jackice/hashline'
TOOLS = ('read', 'bash', 'write', 'edit', 'hashline')


def install_hashline(agent: Path) -> None:
    shutil.copytree(hashline, agent / 'extensions/hashline')
    for native in ('pi-utils', 'pi-natives', 'pi-natives-darwin-arm64'):
        shutil.copytree(Path.home() / f'.pi/agent/npm/node_modules/@oh-my-pi/{native}',
                        agent / f'node_modules/@oh-my-pi/{native}')


def run_case(target: str, pad: int) -> dict:
    with tempfile.TemporaryDirectory(prefix=f'pi-card-owned-{target}-') as directory:
        root = Path(directory)
        (root / 'anchor.txt').write_text('alpha\nbeta\ngamma\n')
        (root / 'notes.txt').write_text('alpha\nbeta\ngamma\n')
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
                   PI_CARD_LAYOUT_OWNED_FAULT=target)
        screen_bytes = capture_tui(
            [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
             '-e', str(observer), '-e', str(fault), '-e', str(repo), '-e', str(provider),
             '--model', 'card-layout-probe/local', '--tools', ','.join(TOOLS), 'Run the owned fault fixture'],
            env, root, b'CARD_LAYOUT_DONE', b'CARD_LAYOUT_DONE', rows=120, cols=100)
        events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
        assert any(item['event'] == 'owned-fault-applied' for item in events), events
        calls = [item for item in events if item['event'] == 'tool-call']
        assert len(calls) == 5, calls
        call_renders = [item for item in events if item['event'] == 'render-call' and item['tool'] == target]
        result_renders = [item for item in events if item['event'] == 'render-result' and item['tool'] == target]
        assert call_renders, call_renders
        assert result_renders, result_renders
        assert max(item['rows'] for item in call_renders) >= 3, call_renders
        assert result_renders[-1]['rows'] == 0, result_renders
        screen = [line.replace(str(root), '<ROOT>') for line in render(screen_bytes, columns=100, lines=120)]
        text = '\n'.join(screen)
        assert 'CARD_LAYOUT_DONE' in text, text[-1000:]
        assert 'faulted owned' not in text, text[-1000:]
        report = {
            'schemaVersion': 1,
            'host': version,
            'target': target,
            'outputPad': pad,
            'callRows': [item['rows'] for item in call_renders],
            'resultRows': [item['rows'] for item in result_renders],
            'screen': screen,
        }
        (repo / f'docs/evidence/card-layout/owned-fault-{version}-{target}-p{pad}.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({'host': version, 'target': target, 'pad': pad, 'callRows': report['callRows'],
                          'resultRows': report['resultRows']}, ensure_ascii=False))
        return report


for pad in (0, 1):
    for target in ('bash', 'read', 'write', 'hashline'):
        run_case(target, pad)
print('CARD_LAYOUT_OWNED_FAULT_PASS')
