import json
import os
from pathlib import Path
import shutil
import tempfile

from terminal import capture_tui

pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要 Pi 1.6.0'
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
probe = repo / 'tests/pty/layout-slot-tools-probe.ts'
tool = os.environ.get('PI_SLOT_TOOL', 'read')

with tempfile.TemporaryDirectory(prefix=f'pi-tool-ui-layout-{tool}-') as directory:
    root = Path(directory)
    (root / 'fixture.txt').write_text('line one\nline two\nline three\n')
    (root / 'notes.txt').write_text('alpha\nbeta\ngamma\n')
    agent = root / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text('{}')
    log = root / 'events.jsonl'
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log), PI_SLOT_TOOL=tool)
    screen = capture_tui([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
                          '-e', str(probe), '--model', 'tool-ui-layout-tools/local', '--tools', tool, f'Run {tool}'],
                         env, root, b'LAYOUT_TOOLS_DONE', b'LAYOUT_TOOLS_DONE', rows=40, cols=100)
    events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    paired = 0
    for position, item in enumerate(events):
        if item['event'] != 'callback-result':
            continue
        earlier = [candidate for candidate in events[max(0, position - 4):position] if candidate['event'] == 'callback-call']
        assert earlier, events[max(0, position - 4):position + 1]
        assert earlier[-1]['frame'] == item['frame']
        paired += 1

    frames = {}
    for item in events:
        if item['event'].startswith('render-'):
            frames.setdefault(item['frame'], []).append(item)
    for number, items in frames.items():
        calls = [index for index, item in enumerate(items) if item['event'] == 'render-call']
        results = [index for index, item in enumerate(items) if item['event'] == 'render-result']
        if calls and results:
            assert min(calls) < min(results), (number, items)
            assert {item['width'] for item in items if item['event'] == 'render-call'} == {item['width'] for item in items if item['event'] == 'render-result'}, items
            assert all(item['callHiddenBeforeResult'] for item in items if item['event'] == 'render-result'), items
            assert all(item['hidden'] for item in items if item['event'] == 'render-call' and item['callRenders'] > 1), items

    evidence = repo / f'docs/evidence/slot-probe-{tool}.json'
    evidence.write_text(json.dumps({
        'id': f'G0-Slot/{tool}/final',
        'status': 'pending',
        'baseline_commits': ['da75b0142cde70ceb2a7b46dbdbf1c3a93f833cc'],
        'candidate_commits': [],
        'versions': {'pi': '1.6.0', 'renderer_shell': 'self'},
        'commands': [f'PI_SLOT_TOOL={tool} python3 tests/pty/layout-slot-tools.py'],
        'fixtures': ['faux provider', f'{tool} fixture'],
        'assertions': ['call callback precedes result callback', 'same-frame width match', 'call hidden after result'],
        'artifacts': [],
        'reviewer': None,
        'remaining_risks': ['streaming/error/media/fallback', 'width/pad matrix', 'resize/replay'],
        'candidate': 'A-tool-probe',
        'host': 'Pi 1.6.0',
        'tool': tool,
        'renderer_shell': 'self',
        'paired_result_callbacks': paired,
        'frames': len(frames),
        'widths': sorted({item['width'] for item in events if item['event'].startswith('render-')}),
        'output_pad': sorted({item['outputPad'] for item in events if item['event'] == 'callback-call'}),
        'call_rendered_before_result': True,
        'call_hidden_after_result': True,
        'screen_has_result': b'TOOLSLOT_RESULT' in screen,
        'screen_has_call': b'TOOLSLOT_CALL' in screen,
        'screen_note': 'raw PTY 累积输出；call 隐藏由 render 事件证明',
        'events': events,
    }, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({
        'tool': tool,
        'paired_result_callbacks': paired,
        'frames': len(frames),
        'widths': sorted({item['width'] for item in events if item['event'].startswith('render-')}),
        'screen_has_result': b'TOOLSLOT_RESULT' in screen,
        'callbacks': len([item for item in events if item['event'].startswith('callback-')]),
    }, ensure_ascii=False))
