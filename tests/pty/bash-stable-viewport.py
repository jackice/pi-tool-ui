import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from screen import render
from terminal import capture_tui


pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要 Pi 1.6+'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
assert tuple(int(part) for part in version.split('.')[:2]) >= (1, 6), version
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
provider = repo / 'tests/pty/bash-viewport-provider.ts'


def run(root: Path, stable: bool, width: int) -> dict:
    work = root / f'{"stable" if stable else "legacy"}-{width}'
    work.mkdir()
    agent = work / 'agent'
    agent.mkdir()
    settings = {
        'packages': [str(repo)],
        'toolUi': {
            'enabled': True,
            'tools': {
                'bash': {
                    'enabled': True,
                    'layout': 'omp',
                    'stableStreamingViewport': stable,
                    'streamingViewportRows': 12,
                },
            },
        },
    }
    (agent / 'settings.json').write_text(json.dumps(settings))
    log = work / 'events.jsonl'
    env = dict(
        PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log),
    )
    output = capture_tui(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
         '-e', str(provider), '--model', 'tool-ui-bash-viewport/local', '--tools', 'bash', 'Run the viewport bash'],
        env, work, b'BASH_VIEWPORT_DONE', b'BASH_VIEWPORT_DONE', rows=60, cols=width,
    )
    events = [json.loads(line) for line in log.read_text().splitlines()]
    frames = [item for item in events if item.get('event') == 'frame' and item.get('width') == width]
    return {
        'frames': frames,
        'resolvers': [item for item in events if item.get('event') == 'resolver'],
        'screen': '\n'.join(render(output, lines=60)),
    }


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-bash-viewport-') as directory:
    root = Path(directory)
    report = {'pi_version': version, 'widths': {}}
    for width in (40, 80, 120):
        stable = run(root, True, width)
        legacy = run(root, False, width)
        assert any(item.get('downstream') for item in stable['resolvers']), '探针未包住 tool-ui bash renderer'
        partial = [item['height'] for item in stable['frames'] if item['partial'] and item['height'] > 0]
        final = [item['height'] for item in stable['frames'] if not item['partial'] and item['height'] > 0]
        legacy_partial = [item['height'] for item in legacy['frames'] if item['partial'] and item['height'] > 0]
        assert partial, f'{width} 缺少 partial 帧'
        assert all(b >= a for a, b in zip(partial, partial[1:])), (width, partial)
        maximum = max(partial)
        frozen = partial[partial.index(maximum):]
        assert set(frozen) == {maximum}, (width, frozen)
        assert final, f'{width} 缺少终态帧'
        assert max(legacy_partial) >= maximum, (width, maximum, max(legacy_partial))
        assert 'line 60' in stable['screen'], stable['screen'][-800:]
        report['widths'][str(width)] = {
            'stable_max': maximum,
            'stable_tail': partial[-10:],
            'stable_final': final[-1],
            'legacy_max': max(legacy_partial),
            'legacy_distinct': sorted(set(legacy_partial)),
            'line_60_visible': True,
        }
        print(f"width {width}: stable {maximum}, legacy {max(legacy_partial)}")
    report['passed'] = True
    out = repo / 'docs/evidence/bash-stable-viewport-pty.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
