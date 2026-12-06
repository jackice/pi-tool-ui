import json
import os
from pathlib import Path
import resource
import subprocess
import tempfile

from screen import render
from terminal import capture_tui

pi = os.environ.get('PI_BIN') or 'pi'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
expected = os.environ.get('PI_EXPECT_VERSION')
assert expected is None or version == expected, (version, expected)

workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
observer = repo / 'tests/pty/card-layout-observer.ts'
candidate = os.environ.get('PI_TOOL_UI_ENTRY')
matrix = Path(os.environ.get('PI_CARD_LAYOUT_EVIDENCE', str(repo / 'docs/evidence/card-layout/runs')))
ECOSYSTEMS = {
    'ask': (workspace / 'pi-ask/tests/pty/ask-pad-provider.ts', 'ask-history', b'ASK_PAD_DONE', 'ask-pad/local'),
    'task': (workspace / 'pi-subagents/tests/pty/task-export-provider.ts', 'task', b'TASK_EXPORT_DONE', 'task-export/local'),
    'lsp': (workspace / 'pi-lsp/test/pty/lsp-joint-provider.ts', 'lsp-joint', b'LSP_JOINT_DONE', 'lsp-joint/local'),
    'dap': (workspace / 'pi-dap/test/pty/dap-joint-provider.ts', 'dap-joint', b'DAP_JOINT_DONE', 'dap-joint/local'),
}
WIDTHS = [40, 80, 120, 160, 240]
PADS = [0, 1]
report = {'schemaVersion': 1, 'host': version, 'widths': WIDTHS, 'pads': PADS, 'cases': {}}

for name, (provider, tool, marker, model) in ECOSYSTEMS.items():
    assert provider.is_file(), provider
    for pad in PADS:
        for width in WIDTHS:
            with tempfile.TemporaryDirectory(prefix=f'joint-{name}-') as directory:
                root = Path(directory)
                agent = root / 'agent'
                agent.mkdir()
                settings = {'outputPad': pad}
                if candidate:
                    settings['toolUi'] = {'enabled': True, 'tools': {'bash': {
                        'enabled': True, 'layout': 'omp', 'runningAnimation': True,
                    }}}
                (agent / 'settings.json').write_text(json.dumps(settings))
                log = root / 'events.jsonl'
                env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color',
                           PI_CODING_AGENT_DIR=str(agent), PI_TELEMETRY='0', PI_TOOL_UI_PROBE_LOG=str(log))
                times0 = os.times()
                stats = {}
                screen = capture_tui(
                    [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session', '-ne',
                     '-e', str(observer), *(['-e', candidate] if candidate else []), '-e', str(provider),
                     '--model', model, '--tools', tool, 'Run the joint fixture'],
                    env, root, marker, marker, rows=120, cols=width, stats=stats)
                times1 = os.times()
                max_rss_mib = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024 / 1024
                events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()] if log.exists() else []
                lines = [line.replace(str(root), '<ROOT>') for line in render(screen, columns=width, lines=120)]
                starts = [line for line in lines if '╭' in line and '╮' in line]
                assert starts, (name, pad, width, lines[-800:])
                frame = starts[0]
                left = frame.index('╭')
                right = frame.rindex('╮')
                inset = min(pad, (width - 1) // 2)
                assert (left, right) == (inset, width - inset - 1), (name, pad, width, left, right, frame)
                report['cases'][f'{name}/w{width}/p{pad}'] = {
                    'left': left, 'right': right, 'frame': frame,
                    'cpuMs': ((times1.children_user - times0.children_user) + (times1.children_system - times0.children_system)) * 1000,
                    'renderCalls': sum(1 for item in events if item.get('event') == 'render-call'),
                    'renderResults': sum(1 for item in events if item.get('event') == 'render-result'),
                    'rssMiB': stats.get('rssMiB')}

# 五工具候选矩阵使用相同 W/P 的运行记录
for pad in PADS:
    for width in WIDTHS:
        path = matrix / f'{version}-w{width}-p{pad}-real.json'
        assert path.is_file(), path
        data = json.loads(path.read_text())
        assert all(data['aligned'].values()), (path, data['aligned'])
        for tool, aligned in data['aligned'].items():
            report['cases'][f'tool-ui/{tool}/w{width}/p{pad}'] = {'aligned': aligned}

out = Path(os.environ.get('PI_JOINT_EVIDENCE', str(repo / f'docs/evidence/card-layout/ecosystem-joint-{version}.json')))
out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'host': version, 'cases': len(report['cases']), 'ecosystems': sorted(ECOSYSTEMS)}, ensure_ascii=False))
print('ECOSYSTEM_JOINT_PASS')
