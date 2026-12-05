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
assert pi, '需要显式 PI_BIN'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
expected = os.environ.get('PI_EXPECT_VERSION')
assert expected is None or version == expected, (version, expected)

workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
hashline = Path.home() / '.pi/agent/npm/node_modules/@jackice/hashline'
provider = repo / 'tests/pty/hashline-provider.ts'


def install_hashline(agent: Path) -> None:
    shutil.copytree(hashline, agent / 'extensions/hashline')
    for native in ('pi-utils', 'pi-natives', 'pi-natives-darwin-arm64'):
        shutil.copytree(Path.home() / f'.pi/agent/npm/node_modules/@oh-my-pi/{native}',
                        agent / f'node_modules/@oh-my-pi/{native}')


def rendered_tools(html_path: Path) -> dict:
    html = html_path.read_text()
    match = re.search(r'<script id="session-data" type="application/json">([^<]+)</script>', html)
    assert match, '导出 HTML 缺少 session-data'
    data = json.loads(base64.b64decode(match.group(1)))
    tools = data.get('renderedTools')
    assert tools, '导出 HTML 未预渲染 hashline'
    return tools


with tempfile.TemporaryDirectory(prefix='pi-card-export-') as directory:
    root = Path(directory)
    (root / 'notes.txt').write_text('alpha\nbeta\ngamma\n')
    agent = root / 'agent'
    agent.mkdir()
    install_hashline(agent)
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(repo)],
        'outputPad': 1,
        'toolUi': {'enabled': True, 'tools': {'edit': {'enabled': True, 'layout': 'omp'}, 'hashline': {'enabled': True, 'layout': 'omp'}}},
    }))
    log = root / 'events.jsonl'
    html = root / 'session.html'
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color',
               PI_CODING_AGENT_DIR=str(agent), PI_TELEMETRY='0', PI_TOOL_UI_PROBE_LOG=str(log))
    export_tui([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--session', str(root / 'session.jsonl'),
                '-e', str(provider), '--model', 'tool-ui-probe/local', '--tools', 'read,hashline',
                'Run the local edit'], env, root, b'BASELINE_HASHLINE_DONE', str(html))
    tools = rendered_tools(html)
    assert len(tools) == 1, tools
    tool_id, value = next(iter(tools.items()))
    assert isinstance(value, dict), value
    assert 'callHtml' in value and 'resultHtmlExpanded' in value, sorted(value)
    collapsed_field = value.get('resultHtmlCollapsed')
    collapsed = '' if collapsed_field is None else html_lib.unescape(re.sub(r'<[^>]+>', '', collapsed_field))
    expanded = html_lib.unescape(re.sub(r'<[^>]+>', '', value['resultHtmlExpanded'] or ''))
    assert collapsed == '', collapsed[-200:]
    assert 'beta2' in expanded, expanded[-400:]
    assert expanded.count('+ beta2') == 1, expanded[-600:]
    assert expanded.count('- beta') == 1, expanded[-600:]
    report = {
        'schemaVersion': 1,
        'host': version,
        'toolId': tool_id,
        'fields': sorted(value),
        'collapsedField': 'resultHtmlCollapsed' in value,
        'collapsedEmpty': collapsed == '',
        'expandedHasBeta2': 'beta2' in expanded,
        'addedMarkerCount': expanded.count('+ beta2'),
        'removedMarkerCount': expanded.count('- beta'),
        'expandedLength': len(expanded),
        'htmlBytes': html.stat().st_size,
    }
    (repo / f'docs/evidence/card-layout/export-hashline-{version}.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
print('CARD_LAYOUT_EXPORT_PASS')
