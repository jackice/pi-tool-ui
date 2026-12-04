import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from terminal import capture_tui


pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要 Pi 1.6+'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
assert tuple(int(part) for part in version.split('.')[:2]) >= (1, 6), version
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
provider = repo / 'tests/pty/card-first-provider.ts'


def run(root: Path, tool: str, card_first: bool, width: int, repeat: int) -> dict:
    work = root / f'{tool}-{"on" if card_first else "off"}-{width}-{repeat}'
    work.mkdir()
    agent = work / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(repo)],
        'toolUi': {
            'enabled': True,
            'tools': {
                tool: {
                    'enabled': True,
                    'layout': 'omp',
                    'cardFirst': card_first,
                },
            },
        },
    }))
    log = work / 'events.jsonl'
    env = dict(
        PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log), PI_CF_TOOL=tool,
        **({'PI_CF_FAST': '1'} if repeat == 99 else {}),
    )
    output = capture_tui(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
         '-e', str(provider), '--model', 'tool-ui-card-first/local', '--tools', tool, 'Run the card first'],
        env, work, b'CARD_FIRST_DONE', b'CARD_FIRST_DONE', rows=60, cols=width,
    )
    events = [json.loads(line) for line in log.read_text().splitlines()]
    frames = [item for item in events if item.get('event') == 'frame' and item.get('width') == width]
    return {
        'frames': frames,
        'resolvers': [item for item in events if item.get('event') == 'resolver'],
        'screen': output.decode(errors='replace'),
    }


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-card-first-') as directory:
    root = Path(directory)
    report = {'pi_version': version, 'tools': {}}
    for tool in ('write', 'bash'):
        entry = {}
        for card_first in (True, False):
            key = 'cardFirst' if card_first else 'baseline'
            entry[key] = {}
            for width in (40, 80, 120):
                runs = [run(root, tool, card_first, width, index) for index in range(3)]
                for item in runs:
                    assert any(row.get('downstream') for row in item['resolvers']), f'{tool} 探针未包住 renderer'
                frames = [frame for item in runs for frame in item['frames'] if frame['slot'] == 'call']
                all_frames = [frame for item in runs for frame in item['frames']]
                result_frames = [frame for frame in all_frames if frame['slot'] == 'result']
                visible = [frame for frame in all_frames if frame['height'] > 0]
                call_visible = [frame for frame in frames if frame['height'] > 0]
                assert visible, (tool, card_first, width, '没有可见帧')
                entry[key][str(width)] = {
                    'calls': len(frames),
                    'visibleCalls': len(call_visible),
                    'bareFrames': sum(1 for frame in visible if frame['bare']),
                    'callBareFrames': sum(1 for frame in call_visible if frame['bare']),
                    'emptyBeforeFirst': next(i for i, frame in enumerate(all_frames) if frame['height'] > 0),
                    'firstBox': visible[0]['box'],
                    'resultFrames': len(result_frames),
                }
                if card_first:
                    assert entry[key][str(width)]['bareFrames'] == 0, (tool, width, '出现裸输入帧')
                    assert visible[0]['box'], (tool, width, '首个可见帧不是卡片')
                    assert result_frames, (tool, width, '缺少 Result 帧')
                    if tool == 'write':
                        assert call_visible, (tool, width, 'Write 缺少可见 Call 帧')
                else:
                    if call_visible:
                        assert entry[key][str(width)]['callBareFrames'] > 0, (tool, width, '关闭 cardFirst 未出现旧裸 Call 帧')
        fast = run(root, tool, True, 80, 99)
        fast_frames = [frame for frame in fast['frames'] if frame['height'] > 0]
        assert fast_frames and fast_frames[0]['box'], (tool, '快速完成首个可见帧不是卡片')
        assert all(not frame['bare'] for frame in fast_frames), (tool, '快速完成出现裸帧')
        entry['fast'] = {'visible': len(fast_frames), 'firstBox': fast_frames[0]['box'], 'bare': 0}
        report['tools'][tool] = entry
    report['passed'] = True
    out = repo / 'docs/evidence/card-first-pty.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
