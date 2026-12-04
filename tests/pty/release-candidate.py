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
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
ui_repo = workspace / 'pi-ui'


def pack(root: Path, destination: Path) -> dict:
    result = subprocess.run(
        ['npm', 'pack', '--json', '--pack-destination', str(destination)],
        cwd=root, capture_output=True, text=True, check=True,
    )
    item = json.loads(result.stdout)[0]
    return {
        'filename': item['filename'],
        'path': str(destination / item['filename']),
        'integrity': item['integrity'],
        'shasum': item['shasum'],
        'version': json.loads((root / 'package.json').read_text())['version'],
    }


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-release-') as directory:
    root = Path(directory)
    packs = root / 'packs'
    packs.mkdir()
    ui = pack(ui_repo, packs)
    tool = pack(repo, packs)

    install = root / 'install'
    install.mkdir()
    env = dict(PATH=os.environ['PATH'], HOME=str(install), npm_config_cache=str(root / 'npm-cache'), TERM='xterm-256color')
    subprocess.run(
        ['npm', 'install', '--legacy-peer-deps', '--ignore-scripts', '--no-audit', '--no-fund',
         ui['path'], tool['path']],
        cwd=install, env=env, capture_output=True, text=True, check=True,
    )
    resolved_ui = json.loads((install / 'node_modules/@jackice/pi-ui/package.json').read_text())
    resolved_tool = json.loads((install / 'node_modules/@jackice/pi-tool-ui/package.json').read_text())
    assert resolved_ui['version'] == ui['version']
    assert resolved_tool['version'] == tool['version']
    assert resolved_tool['dependencies']['@jackice/pi-ui'] == ui['version']
    copies = list((install / 'node_modules').rglob('@jackice/pi-ui/package.json'))
    assert len(copies) == 1, copies

    node_check = """
import { WriteView, BashView, plainTheme } from '@jackice/pi-ui';
const theme = plainTheme();
const content = Array.from({ length: 20 }, (_, index) => `line ${index + 1}`).join('\\n');
const write = new WriteView(theme, { model: { status: 'streaming', path: 'a.ts', content, argsComplete: false }, expanded: false, config: { layout: 'omp', stableStreamingViewport: true, viewport: { previousHeight: () => 0 } } });
write.render(60);
const bash = new BashView(theme, { model: { status: 'running', command: 'run', output: content }, expanded: false, config: { layout: 'omp', stableStreamingViewport: true, viewport: { previousHeight: () => 0 } } });
bash.render(60);
console.log(JSON.stringify({ write: typeof write.viewportDraft, bash: typeof bash.viewportDraft }));
"""
    node = subprocess.run(['node', '--input-type=module', '-e', node_check], cwd=install, capture_output=True, text=True, check=True)
    exported = json.loads(node.stdout)
    assert exported == {'write': 'function', 'bash': 'function'}, exported

    work = root / 'agent-work'
    work.mkdir()
    agent = work / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(install / 'node_modules/@jackice/pi-tool-ui')],
        'toolUi': {'enabled': True, 'tools': {
            'write': {'enabled': True, 'layout': 'omp'},
            'bash': {'enabled': True, 'layout': 'omp'},
        }},
    }))
    log = work / 'events.jsonl'
    provider = repo / 'tests/pty/card-first-provider.ts'
    env = dict(
        PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent), PI_TOOL_UI_PROBE_LOG=str(log), PI_CF_TOOL='multi',
        PI_CF_FAST='1', PI_CF_CALLS='4',
    )
    capture_tui(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
         '-e', str(provider), '--model', 'tool-ui-card-first/local', '--tools', 'write,bash', 'Run release smoke'],
        env, work, b'CARD_FIRST_DONE', b'CARD_FIRST_DONE', rows=60, cols=80,
    )
    events = [json.loads(line) for line in log.read_text().splitlines()]
    frames = [item for item in events if item.get('event') == 'frame' and item.get('height', 0) > 0]
    assert frames, '发布 smoke 没有可见帧'
    assert all(frame['box'] for frame in frames), '默认配置出现非卡片帧'
    assert all(not frame['bare'] for frame in frames), '默认配置出现裸帧'

    report = {
        'pi_version': version,
        'pi_ui': {key: value for key, value in ui.items() if key != 'path'},
        'pi_tool_ui': {key: value for key, value in tool.items() if key != 'path'},
        'resolved_versions': {'pi_ui': resolved_ui['version'], 'pi_tool_ui': resolved_tool['version']},
        'single_pi_ui_copy': True,
        'exports': exported,
        'default_card_first_visible_frames': len(frames),
        'default_card_first_bare_frames': 0,
        'passed': True,
        'publish_pending': True,
    }
    out = repo / 'docs/evidence/release-1.2.6.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
