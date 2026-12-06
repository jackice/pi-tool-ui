import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from collections import Counter

import pyte

from screen import render
from terminal import capture_tui


pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要 Pi 1.6+'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
assert tuple(int(part) for part in version.split('.')[:2]) >= (1, 6), version
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
provider = repo / 'tests/pty/bash-viewport-provider.ts'
probe_mode = os.environ.get('PI_BASH_INVALIDATE_PROBE', '0')
invalidate_probe = probe_mode in ('1', 'glyph', 'budget-off', 'budget-on')
budget = probe_mode.startswith('budget-')
cards = int(os.environ.get('PI_BASH_PROBE_CARDS', '1'))
candidate = os.environ.get('PI_TOOL_UI_PROBE_PACKAGE', str(repo))
workload = os.environ.get('PI_BASH_PROBE_WORKLOAD')


def run(root: Path, stable: bool, width: int) -> dict:
    work = root / f'{"stable" if stable else "legacy"}-{width}'
    work.mkdir()
    agent = work / 'agent'
    agent.mkdir()
    settings = {
        'packages': [candidate],
        'toolUi': {
            'enabled': True,
            'tools': {
                'bash': {
                    'enabled': True,
                    'layout': 'omp',
                    'runningAnimation': 'ascii' if os.environ.get('PI_BASH_ASCII') == '1' else probe_mode == 'budget-on',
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
        PI_BASH_INVALIDATE_PROBE=probe_mode,
        PI_BASH_PROBE_CARDS=str(cards),
        **({'PI_BASH_PROBE_WORKLOAD': workload} if workload else {}),
    )
    done = b'END' if workload == 'narrow' else b'BASH_VIEWPORT_DONE'
    output = capture_tui(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
         '-e', str(provider), '--model', 'tool-ui-bash-viewport/local', '--tools', 'bash', 'Run the viewport bash'],
        env, work, done, done, rows=160 if budget else 60, cols=width,
    )
    events = [json.loads(line) for line in log.read_text().splitlines()]
    frames = [item for item in events if item.get('event') == 'frame' and item.get('width') == width]
    return {
        'frames': frames,
        'resolvers': [item for item in events if item.get('event') == 'resolver'],
        'events': events,
        'wire': output,
        'screen': '\n'.join(render(output, lines=60)),
    }


def count_visible_running(wire):
    terminal = pyte.Screen(80, 160)
    stream = pyte.Stream(terminal)
    maximum = 0
    for frame in wire.decode(errors='replace').split('\x1b[?2026l'):
        stream.feed(frame + '\x1b[?2026l')
        rows = terminal.display
        maximum = max(maximum, sum(
            '│ quiet-start-' in row and next_row.strip().startswith('╰')
            and any(glyph in next_row for glyph in '●⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏')
            for row, next_row in zip(rows, rows[1:])
        ))
    return maximum


def budget_report(events, wire):
    starts = {e['toolCallId']: e['elapsedMs'] for e in events if e['event'] == 'execution-start'}
    ends = {e['toolCallId']: e['elapsedMs'] for e in events if e['event'] == 'execution-end'}
    assert len(starts) == cards and starts.keys() == ends.keys(), (starts, ends)
    lo = max(starts.values()) + 1000
    hi = lo + 2000
    assert hi < min(ends.values()), (lo, hi, ends)
    window = [e for e in events if lo <= e['elapsedMs'] < hi]
    counts = Counter(e['event'] for e in window)
    active_timers = peak_timers = 0
    for event in events:
        if event['event'] == 'animation-timer':
            active_timers += 1
            peak_timers = max(peak_timers, active_timers)
        elif event['event'] == 'animation-timer-stop':
            active_timers -= 1
    assert active_timers == 0, active_timers
    visible = count_visible_running(wire)
    assert visible == cards, (visible, cards)
    tick = None
    invalidations = {}
    for e in events:
        if e['event'] == 'animation-tick':
            tick = e['elapsedMs']
            invalidations[tick] = set()
        if e['event'] == 'card-invalidate':
            tool = e['toolCallId']
            assert tick is not None and starts[tool] <= e['elapsedMs'] < ends[tool]
            assert tool not in invalidations[tick], e
            invalidations[tick].add(tool)
    if probe_mode == 'budget-on':
        assert peak_timers == 1 and 0 < counts['animation-tick'] <= 18, (peak_timers, counts)
        assert counts['body-render'] == counts['viewport-commit'] == 0, counts
        assert all(len(tools) == cards for t, tools in invalidations.items() if lo <= t < hi), invalidations
    else:
        assert peak_timers == counts['animation-tick'] == counts['card-invalidate'] == 0, counts
    return {'startMs': lo, 'endMs': hi, 'visible': visible, 'timers': peak_timers, 'counts': counts}


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-bash-viewport-') as directory:
    root = Path(directory)
    if invalidate_probe:
        report = run(root, True, 5 if workload == 'narrow' else 80)
        events = report['events']
        if budget:
            if workload:
                if workload == 'narrow':
                    assert any(e['partial'] and e['height'] for e in report['frames'])
                    assert not any(e['event'] == 'animation-timer' for e in events), '无角标时启动了动画定时器'
                if workload == 'fold' and probe_mode == 'budget-on':
                    wrapped = [e['rows'] for e in events if e['event'] == 'tick-wrap']
                    assert wrapped and set(wrapped) == {1}, ('动画 tick 包装的行数', sorted(set(wrapped)))
                print(json.dumps({'pi_version': version, 'mode': probe_mode, 'workload': workload, 'events': events}, ensure_ascii=False))
                raise SystemExit(0)
            print(json.dumps({'pi_version': version, 'mode': probe_mode, 'cards': cards,
                              'steady': budget_report(events, report['wire']), 'events': events}, ensure_ascii=False))
            raise SystemExit(0)
        assert [e['pulse'] for e in events if e['event'] == 'pulse'] == [1, 2, 3], events
        partial = [f for f in report['frames'] if f['partial'] and f['pulse'] and
                   any('quiet-start' in row for row in f['rows']) and
                   not any('quiet-end' == row.strip() for row in f['rows'])]
        assert {f['pulse'] for f in partial} == {1, 2, 3}, events
        assert any(not f['partial'] and f['height'] > 0 for f in report['frames']), events
        if probe_mode == 'glyph':
            glyphs = '⠋⠙⠹'
            baseline = next(f for f in reversed(report['frames']) if f['partial'] and f['pulse'] == 0 and '●' in f['rows'][-1])
            for trigger in (e for e in events if e['event'] == 'pulse'):
                pulse = trigger['pulse']
                glyph = glyphs[pulse - 1]
                window = [e for e in events if e.get('pulse') == pulse and
                          trigger['elapsedMs'] <= e['elapsedMs'] < trigger['elapsedMs'] + 160]
                assert not any(e['event'] in ('body-render', 'viewport-commit') for e in window), window
                frames = [e for e in window if e['event'] == 'frame']
                expected = [*baseline['rows'][:-1], baseline['rows'][-1].replace('●', glyph)]
                assert frames and all(f['rows'] == expected and f['generation'] == baseline['generation'] for f in frames), frames
                assert sum(e['event'] == 'terminal-draw' and glyph in e.get('glyphs', '') for e in window) == 1, window
                assert glyph.encode() in report['wire'], glyph
            assert all(not any(glyph in row for glyph in glyphs) for f in report['frames'] if not f['partial'] for row in f['rows'])
        print(json.dumps({'pi_version': version, 'events': events}, ensure_ascii=False))
        raise SystemExit(0)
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
