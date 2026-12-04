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
provider = repo / 'tests/pty/write-viewport-provider.ts'

expected_content = '\n'.join(
    (f"line {index + 1} {'x' * 150}" if index % 6 == 0 else f"line {index + 1}")
    for index in range(48)
)


def run(root: Path, stable: bool, width: int) -> dict:
    work = root / f'{"stable-on" if stable else "stable-off"}-{width}'
    work.mkdir()
    agent = work / 'agent'
    agent.mkdir()
    settings = {
        'packages': [str(repo)],
        'toolUi': {
            'enabled': True,
            'tools': {
                'write': {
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
        PATH=os.environ['PATH'],
        HOME=str(work),
        TERM='xterm-256color',
        PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent),
        PI_TOOL_UI_PROBE_LOG=str(log),
    )
    output = capture_tui(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
         '-e', str(provider), '--model', 'tool-ui-viewport/local', '--tools', 'write', 'Run the viewport write'],
        env, work, b'VIEWPORT_DONE', b'VIEWPORT_DONE', rows=60, cols=width,
    )
    events = [json.loads(line) for line in log.read_text().splitlines()]
    frames = [item for item in events if item.get('event') == 'frame' and item.get('width') == width]
    callbacks = [item for item in events if item.get('event') == 'callback']
    resolvers = [item for item in events if item.get('event') == 'resolver']
    return {
        'work': work,
        'frames': frames,
        'callbacks': callbacks,
        'resolvers': resolvers,
        'screen': '\n'.join(render(output, lines=60)),
        'bytes': (work / 'viewport.txt').read_text() if (work / 'viewport.txt').exists() else None,
    }


def heights(result: dict, slot: str, phases: tuple[str, ...]) -> list[int]:
    values = [item['height'] for item in result['frames'] if item['slot'] == slot and item['phase'] in phases]
    return [value for value in values if value > 0]


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-viewport-') as directory:
    root = Path(directory)
    streaming_phases = ('call-args', 'call-args-complete', 'result-partial', 'result-args-complete')
    evidence = {'pi_version': version, 'widths': {}, 'frames_total': 0}
    for width in (40, 80, 120):
        entry = {}
        for stable in (True, False):
            result = run(root, stable, width)
            if stable:
                assert result['callbacks'], '没有收到 Write renderer 回调'
                assert any(item.get('downstream') for item in result['resolvers']), '探针未包住 tool-ui renderer'
                assert '╭─ Write' in result['screen'], result['screen'][-800:]
            call = heights(result, 'call', streaming_phases)
            partial = heights(result, 'result', streaming_phases)
            final = heights(result, 'result', ('result-final',))
            entry['stable' if stable else 'baseline'] = {
                'call': call,
                'partial': partial,
                'final': final,
                'bytes': result['bytes'],
            }
            evidence['frames_total'] += len(result['frames'])
            if stable:
                assert result['bytes'] == expected_content, '写入字节不一致'
                assert call, f'{width} 缺少流式 Call 帧'
                for sequence in (call, partial):
                    if not sequence:
                        continue
                    assert all(value <= 14 for value in sequence), (width, sequence)
                    assert all(b >= a for a, b in zip(sequence, sequence[1:])), (width, sequence)
                    first = sequence.index(14) if 14 in sequence else -1
                    assert first >= 0, (width, sequence)
                    assert set(sequence[first:]) == {14}, (width, sequence)
                assert final, f'{width} 缺少终态帧'
            else:
                assert result['bytes'] == expected_content, '对照组写入字节不一致'
                heights_all = call + partial
                assert heights_all, f'{width} 对照组无帧'
                assert any(value > 14 for value in heights_all), (width, heights_all[:20])
                assert len(set(heights_all)) > 1, (width, '对照组高度未出现波动')
        evidence['widths'][str(width)] = {
            'stable_max': max(entry['stable']['call'] + entry['stable']['partial']),
            'stable_tail': entry['stable']['call'][-10:],
            'stable_final': entry['stable']['final'][-1] if entry['stable']['final'] else None,
            'baseline_distinct': sorted(set(entry['baseline']['call'] + entry['baseline']['partial'])),
            'bytes_equal': entry['stable']['bytes'] == entry['baseline']['bytes'] == expected_content,
        }
        print(f"width {width}: stable max {evidence['widths'][str(width)]['stable_max']}, "
              f"baseline {evidence['widths'][str(width)]['baseline_distinct']}")

    out = repo / 'docs/evidence/write-stable-viewport-pty.json'
    out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(evidence, ensure_ascii=False))
