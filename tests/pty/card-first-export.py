import base64
import html as html_lib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from terminal import export_tui


pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要 Pi 1.6+'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
assert tuple(int(part) for part in version.split('.')[:2]) >= (1, 6), version
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
provider = repo / 'tests/pty/card-first-provider.ts'


CHROME = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')


def visible_text(html_path: Path) -> str:
    document = html_path.read_text()
    if CHROME.is_file():
        result = subprocess.run(
            [str(CHROME), '--headless=new', '--disable-gpu', '--no-sandbox', '--virtual-time-budget=2000',
             '--dump-dom', f'file://{html_path}'],
            capture_output=True, text=True, timeout=60,
        )
        document = result.stdout or document
    document = re.sub(r'<script[\s\S]*?</script>', '', document)
    document = re.sub(r'<style[\s\S]*?</style>', '', document)
    return re.sub(r'\s+', ' ', html_lib.unescape(re.sub(r'<[^>]+>', ' ', document)))


def export_session(root: Path, name: str, tool: str, card_first: bool, session: Path) -> dict:
    work = root / name
    work.mkdir()
    agent = work / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(repo)],
        'toolUi': {
            'enabled': True,
            'tools': {tool: {'enabled': True, 'layout': 'omp', 'cardFirst': card_first}},
        },
    }))
    html = work / 'session.html'
    env = dict(
        PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent), PI_CF_TOOL=tool, PI_CF_FAST='1',
        PI_TOOL_UI_PROBE_LOG=str(work / 'events.jsonl'),
    )
    export_tui(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--session', str(session),
         '-e', str(provider), '--model', 'tool-ui-card-first/local'],
        env, work, b'ctrl+o', str(html),
    )
    document = html.read_text()
    match = re.search(r'<script id="session-data" type="application/json">([^<]+)</script>', document)
    assert match, '导出 HTML 缺少 session-data'
    data = json.loads(base64.b64decode(match.group(1)))
    return {
        'rendered_tools': data.get('renderedTools'),
        'entries': json.dumps(normalize(data.get('entries')), ensure_ascii=False).replace(str(work), '<WORK>'),
        'document': document,
        'html_path': html,
    }


def normalize(value):
    if isinstance(value, dict):
        ignored = {
            'id', 'parentId', 'timestamp', 'durationMs', 'api',
            'usage', 'cost', 'cacheRead', 'cacheWrite', 'totalTokens', 'input', 'output',
        }
        return {key: normalize(item) for key, item in value.items() if key not in ignored}
    if isinstance(value, list):
        return [normalize(item) for item in value]
    return value


def run(root: Path, tool: str, card_first: bool, scenario: str = 'success', tag: str = '') -> dict:
    work = root / f'{tool}-{"on" if card_first else "off"}-{scenario}{tag}'
    work.mkdir()
    (work / 'dir').mkdir()
    agent = work / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(repo)],
        'toolUi': {
            'enabled': True,
            'tools': {tool: {'enabled': True, 'layout': 'omp', 'cardFirst': card_first}},
        },
    }))
    session = work / 'session.jsonl'
    html = work / 'session.html'
    env = dict(
        PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent), PI_CF_TOOL=tool, PI_CF_FAST='1', PI_CF_CASE=scenario,
        PI_TOOL_UI_PROBE_LOG=str(work / 'events.jsonl'),
    )
    export_tui(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--session', str(session),
         '-e', str(provider), '--model', 'tool-ui-card-first/local', '--tools', tool, 'Run the card first'],
        env, work, b'CARD_FIRST_DONE', str(html),
    )
    document = html.read_text()
    match = re.search(r'<script id="session-data" type="application/json">([^<]+)</script>', document)
    assert match, '导出 HTML 缺少 session-data'
    data = json.loads(base64.b64decode(match.group(1)))
    entries = json.dumps(normalize(data.get('entries')), ensure_ascii=False).replace(str(work), '<WORK>')
    return {
        'rendered_tools': data.get('renderedTools'),
        'entries': entries,
        'document': document,
        'session_path': session,
        'html_path': html,
    }


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-card-first-export-') as directory:
    root = Path(directory)
    report = {'pi_version': version, 'tools': {}}
    for tool in ('write', 'bash'):
        report['tools'][tool] = {}
        for scenario in ('success', 'error', 'empty'):
            on = run(root, tool, True, scenario)
            off = run(root, tool, False, scenario)
            assert not on['rendered_tools'], (tool, scenario, 'Card First 意外进入预渲染工具')
            assert not off['rendered_tools'], (tool, scenario, '基线意外进入预渲染工具')
            assert '╭' not in on['document'] and 'CARD_CALL' not in on['document'] and 'CARD_RESULT' not in on['document'], (tool, scenario)
            assert on['entries'] == off['entries'], (tool, scenario, 'CF ON/OFF 导出数据不一致')
            if scenario == 'success':
                marker = 'cf.txt' if tool == 'write' else 'cf-line-1'
                assert marker in on['entries'], (tool, scenario)
            elif scenario == 'error':
                assert 'EISDIR' in on['entries'] or 'exit' in on['entries'].lower(), (tool, scenario)
            on_text = visible_text(on['html_path'])
            off_text = visible_text(off['html_path'])
            markers = {
                'success': ('cf.txt' if tool == 'write' else 'cf-line-1'),
                'error': ('EISDIR' if tool == 'write' else 'exit 3'),
                'empty': ('Successfully wrote' if tool == 'write' else 'true'),
            }
            marker = markers[scenario]
            on_count = on_text.count(marker)
            off_count = off_text.count(marker)
            assert on_count == off_count, (tool, scenario, 'CF 改变可见 DOM 计数', on_count, off_count)
            assert on_count >= 1, (tool, scenario, '导出 DOM 缺少内容', marker)
            assert '╭' not in on_text, (tool, scenario, '导出出现自定义卡片框')
            report['tools'][tool][scenario] = {
                'rendered_tools': False,
                'entries_equal_on_off': True,
                'no_duplicate_card_html': True,
                'dom_marker_count': on_count,
            }
    for tool in ('write', 'bash'):
        source = run(root, tool, True, 'success', tag='-noresult-source')
        session = source['session_path']
        lines = [line for line in session.read_text().splitlines() if '"toolResult"' not in line]
        incomplete = root / f'{tool}-no-result.jsonl'
        incomplete.write_text('\n'.join(lines) + '\n')
        on = export_session(root, f'{tool}-no-result-on', tool, True, incomplete)
        off = export_session(root, f'{tool}-no-result-off', tool, False, incomplete)
        assert on['entries'] == off['entries'], (tool, 'no-result ON/OFF 不一致')
        assert 'CARD_CALL' not in on['document'] and 'CARD_RESULT' not in on['document'], tool
        on_text = visible_text(on['html_path'])
        off_text = visible_text(off['html_path'])
        marker = 'cf.txt' if tool == 'write' else 'cf-line-1'
        report['tools'][tool]['no_result'] = {
            'entries_equal_on_off': True,
            'rendered_tools': bool(on['rendered_tools']),
            'visible_call_marker_on': on_text.count(marker),
            'visible_dom_equal': on_text == off_text,
        }

    report['passed'] = True
    report['scope'] = 'success/error/empty/no-result export; history replay covered separately'
    out = repo / 'docs/evidence/card-first-export.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
