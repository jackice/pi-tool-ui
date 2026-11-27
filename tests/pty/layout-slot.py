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
probe = repo / 'tests/pty/layout-slot-probe.ts'

with tempfile.TemporaryDirectory(prefix='pi-tool-ui-layout-slot-') as directory:
    root = Path(directory)
    agent = root / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text('{}')
    log = root / 'events.jsonl'
    fail = os.environ.get('PI_SLOT_FAIL') == '1'
    shell = os.environ.get('PI_SLOT_SHELL', 'self')
    cols = int(os.environ.get('PI_SLOT_COLS', '100'))
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log))
    if fail:
        env['PI_SLOT_FAIL'] = '1'
    env['PI_SLOT_SHELL'] = shell
    screen = capture_tui([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
                          '-e', str(probe), '--model', 'tool-ui-layout-probe/local', '--tools', 'bash', 'Run the local bash'],
                         env, root, b'LAYOUT_SLOT_DONE', b'LAYOUT_SLOT_DONE', rows=40, cols=cols)
    events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    callbacks = [item for item in events if item['event'].startswith('callback-')]
    renders = [item for item in events if item['event'].startswith('render-')]

    def index(event):
        return events.index(event)

    # 每个 result callback 必须与同一帧的前一个 call callback 配对。
    paired = 0
    for position, item in enumerate(events):
        if item['event'] != 'callback-result':
            continue
        earlier = [candidate for candidate in events[max(0, position - 3):position] if candidate['event'] == 'callback-call']
        assert earlier, events[max(0, position - 3):position + 1]
        assert earlier[-1]['frame'] == item['frame']
        paired += 1

    # 每帧 call 先于 result 渲染。
    frames = {}
    for item in renders:
        frames.setdefault(item['frame'], []).append(item)
    for number, items in frames.items():
        call_renders = [index for index, item in enumerate(items) if item['event'] == 'render-call']
        result_renders = [index for index, item in enumerate(items) if item['event'] == 'render-result']
        if call_renders and result_renders:
            assert min(call_renders) < min(result_renders), (number, items)

    # 同一帧 call/result 宽度一致；正常路径 result 渲染前 call 已隐藏。
    for number, items in frames.items():
        call_items = [item for item in items if item['event'] == 'render-call']
        result_items = [item for item in items if item['event'] == 'render-result']
        if call_items and result_items:
            assert {item['width'] for item in call_items} == {item['width'] for item in result_items}, items
            if not fail:
                assert all(item['hidden'] for item in call_items if item['callRenders'] > 1), items
                assert all(item['callHiddenBeforeResult'] for item in result_items), items
            else:
                assert not any(item['hidden'] for item in call_items), items

    # final 后不得再有可见 call 帧；失败预检路径必须保留可见 call 与安全回退。
    final_positions = [position for position, item in enumerate(events)
                       if item['event'] == 'callback-result' and item['isPartial'] is False]
    final_index = final_positions[-1]
    visible_calls = [item for item in events[final_index + 1:]
                     if item['event'] == 'render-call' and not item['hidden']]
    if fail:
        assert visible_calls, events[final_index:]
        assert b'OMPSLOT_CALL' in screen and b'OMPSLOT_FALLBACK' in screen, screen[-2000:]
    else:
        assert not visible_calls, visible_calls
        assert b'OMPSLOT_RESULT' in screen, screen[-2000:]

    base = 'slot-probe-fail' if fail else 'slot-probe' if shell == 'self' else 'slot-probe-default-shell'
    suffix = '' if cols == 100 else f'-{cols}'
    evidence = repo / f'docs/evidence/{base}{suffix}.json'
    evidence.write_text(json.dumps({
        'id': 'G0-Slot/bash/' + ('preflight-fail' if fail else 'final-partial' if shell == 'self' else 'default-shell'),
        'status': 'pending',
        'baseline_commits': ['da75b0142cde70ceb2a7b46dbdbf1c3a93f833cc'],
        'candidate_commits': [],
        'versions': {'pi': '1.6.0', 'renderer_shell': shell, 'cols': cols},
        'commands': [f'python3 tests/pty/layout-slot.py (PI_SLOT_COLS={cols}' + (' PI_SLOT_FAIL=1)' if fail else ' PI_SLOT_SHELL=default)' if shell == 'default' else ')')],
        'fixtures': ['faux provider', 'bash printf first; sleep; printf second'],
        'assertions': ['call callback precedes result callback', 'same-frame width match', 'preflight failure keeps call visible'],
        'artifacts': [],
        'reviewer': None,
        'remaining_risks': ['resize', 'media', '历史 replay', 'W=1/2/40/80 与 pad=0/1/3 矩阵'],
        'candidate': 'A-preflight-fail' if fail else 'A-pending-review',
        'host': 'Pi 1.6.0',
        'renderer_shell': shell,
        'paired_result_callbacks': paired,
        'frames': len(frames),
        'widths': sorted({item['width'] for item in renders}),
        'output_pad': sorted({item['outputPad'] for item in callbacks}),
        'call_rendered_before_result': True,
        'call_hidden_after_result': not fail,
        'no_visible_call_after_final': not fail,
        'events': events,
        'screen_has_result': b'OMPSLOT_RESULT' in screen,
        'screen_has_fallback': b'OMPSLOT_FALLBACK' in screen,
        'screen_has_call': b'OMPSLOT_CALL' in screen,
        'screen_note': '捕获为 raw PTY 累积输出；不能据此证明最终屏幕不含 call，隐藏由 render 事件证明',
    }, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({key: value for key, value in {
        'paired_result_callbacks': paired,
        'frames': len(frames),
        'widths': sorted({item['width'] for item in renders}),
        'output_pad': sorted({item['outputPad'] for item in callbacks}),
        'screen_has_result': b'OMPSLOT_RESULT' in screen,
        'screen_has_fallback': b'OMPSLOT_FALLBACK' in screen,
        'callbacks': len(callbacks),
        'renders': len(renders),
    }.items()}, ensure_ascii=False))
