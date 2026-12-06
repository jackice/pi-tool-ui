import hashlib
import json
import os
from pathlib import Path
import pty
import select
import shutil
import subprocess
import tempfile
import time

import fcntl
import struct
import termios


pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要 Pi 1.6+'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
ui_repo = workspace / 'pi-ui'


def stage_candidate_pack(root: Path, destination: Path, ui_version: str) -> Path:
    staging = destination / 'candidate-src'
    staging.mkdir()
    shutil.copytree(root / 'dist', staging / 'dist')
    for name in ('README.md', 'CHANGELOG.md', 'LICENSE'):
        if (root / name).exists():
            shutil.copy(root / name, staging / name)
    package = json.loads((root / 'package.json').read_text())
    package['dependencies']['@jackice/pi-ui'] = ui_version
    package.get('scripts', {}).pop('prepack', None)
    (staging / 'package.json').write_text(json.dumps(package, indent=2) + '\n')
    name = npm_pack(staging, destination)
    return destination / name


def npm_pack(root: Path, destination: Path) -> str:
    result = subprocess.run(
        ['npm', 'pack', '--json', '--pack-destination', str(destination)],
        cwd=root, capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)[0]['filename']


def install(root: Path, spec: list[str]) -> None:
    root.mkdir()
    env = dict(PATH=os.environ['PATH'], HOME=str(root), npm_config_cache=str(root / 'npm-cache'), TERM='xterm-256color')
    subprocess.run(
        ['npm', 'install', '--legacy-peer-deps', '--ignore-scripts', '--no-audit', '--no-fund',
         '--fetch-retries=2', '--fetch-timeout=30000', *spec],
        cwd=root, env=env, capture_output=True, text=True, check=True,
    )


def run_node(root: Path, source: str) -> str:
    result = subprocess.run(
        ['node', '--input-type=module', '-e', source],
        cwd=root, capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def start_pi(work: Path, package: Path, stable: bool = True, animation: bool = False) -> None:
    work.mkdir()
    agent = work / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(package)],
        'toolUi': {'enabled': True, 'tools': {
            'write': {'enabled': True, 'layout': 'omp', 'stableStreamingViewport': stable},
            'bash': {'enabled': True, 'layout': 'omp', 'runningAnimation': animation},
        }},
    }))
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 100, 0, 0))
    env = dict(PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent))
    process = subprocess.Popen(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session'],
        stdin=slave, stdout=slave, stderr=slave, cwd=work, env=env,
    )
    os.close(slave)
    output = bytearray()
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.02)[0]:
                output.extend(os.read(master, 65536))
                if b'ctrl+o' in output.lower():
                    break
        text = output.decode(errors='replace')
        assert 'Failed to load extension' not in text, text[-1500:]
        assert 'ctrl+o' in text.lower(), text[-1500:]
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)


CANDIDATE_CHECK = """
import { WriteView, BashView, OutputBlock, plainTheme } from '@jackice/pi-ui';
const theme = plainTheme();
const content = Array.from({ length: 30 }, (_, index) => `line ${index + 1}`).join('\\n');
const write = new WriteView(theme, {
  model: { status: 'streaming', path: 'a.ts', content, argsComplete: false },
  expanded: false,
  config: { layout: 'omp', stableStreamingViewport: true, streamingViewportRows: 6, viewport: { previousHeight: () => 0 } },
});
const writeRows = write.render(60);
const bash = new BashView(theme, {
  model: { status: 'running', command: 'run', output: content },
  expanded: false,
  config: { layout: 'omp', stableStreamingViewport: true, streamingViewportRows: 6, viewport: { previousHeight: () => 0 } },
});
bash.render(60);
const output = new OutputBlock(theme, { rows: [content], ansi: false, preview: { direction: 'tail', maxVisualRows: 6, expanded: false, stableViewport: { capacity: 6, previousHeight: 0 } } });
output.render(40);
console.log(JSON.stringify({
  writeHeight: write.viewportDraft()?.height,
  bashHeight: bash.viewportDraft()?.height,
  outputHeight: output.viewportLayout()?.height,
  writeRows: writeRows.length,
}));
"""

OLD_CHECK = """
import { WriteView, BashView, plainTheme } from '@jackice/pi-ui';
const theme = plainTheme();
const content = Array.from({ length: 30 }, (_, index) => `line ${index + 1}`).join('\\n');
const write = new WriteView(theme, {
  model: { status: 'running', path: 'a.ts', content, argsComplete: true },
  expanded: false,
  config: { layout: 'omp' },
});
const rows = write.render(60);
const bash = new BashView(theme, { model: { status: 'success', command: 'run', output: content }, expanded: false, config: { layout: 'omp' } });
bash.render(60);
console.log(JSON.stringify({ hasDraft: typeof write.viewportDraft === 'function', rows: rows.length }));
"""


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-viewport-package-') as directory:
    root = Path(directory)
    packs = root / 'packs'
    packs.mkdir()
    ui_version = json.loads((ui_repo / 'package.json').read_text())['version']
    ui_tar = Path(os.environ['PI_UI_TARBALL']) if os.environ.get('PI_UI_TARBALL') else packs / npm_pack(ui_repo, packs)
    tool_tar = Path(os.environ['PI_TOOL_UI_TARBALL']) if os.environ.get('PI_TOOL_UI_TARBALL') else stage_candidate_pack(repo, packs, ui_version)
    f4 = os.environ.get('PI_F4_PACK_SMOKE') == '1'

    candidate = root / 'candidate'
    install(candidate, [str(tool_tar), str(ui_tar)])
    copies = [path for path in candidate.rglob('node_modules/@jackice/pi-ui/package.json')]
    assert len(copies) == 1, copies
    resolved = json.loads(copies[0].read_text())['version']
    assert resolved == ui_version, (resolved, ui_version)
    runtime_copies = [path for path in candidate.rglob('node_modules/@earendil-works/pi-tui/package.json')]
    assert not runtime_copies, runtime_copies
    result = json.loads(run_node(candidate, CANDIDATE_CHECK))
    assert result['writeHeight'] == 6, result
    assert result['bashHeight'] == 6, result
    assert result['outputHeight'] == 6, result

    start_pi(root / 'candidate-start', candidate / 'node_modules/@jackice/pi-tool-ui',
             animation=f4)
    start_pi(root / 'candidate-rollback', candidate / 'node_modules/@jackice/pi-tool-ui', stable=False)

    production = root / 'production'
    old_tool, old_ui = ('1.2.8', '0.10.2') if f4 else ('1.2.5', '0.9.2')
    install(production, [f'@jackice/pi-tool-ui@{old_tool}', f'@jackice/pi-ui@{old_ui}'])
    old = json.loads(run_node(production, OLD_CHECK))
    assert old['hasDraft'] is f4, old
    if f4:
        assert run_node(candidate, "import { BashView } from '@jackice/pi-ui'; console.log(typeof BashView.prototype.renderRunningGlyph)") == 'function'
        assert run_node(production, "import { BashView } from '@jackice/pi-ui'; console.log(typeof BashView.prototype.renderRunningGlyph)") == 'undefined'
    assert old['rows'] > 2, old

    start_pi(root / 'production-start', production / 'node_modules/@jackice/pi-tool-ui')

    ui_sha = hashlib.sha256(ui_tar.read_bytes()).hexdigest()
    tool_sha = hashlib.sha256(tool_tar.read_bytes()).hexdigest()
    entry_sha = hashlib.sha256(
        (candidate / 'node_modules/@jackice/pi-tool-ui/dist/index.js').read_bytes()).hexdigest()
    report = {
        'schemaVersion': 1,
        'pi_version': version,
        'tarballSha256': tool_sha,
        'entrySha256': entry_sha,
        'piUiSha256': ui_sha,
        'candidate': {'pi_ui': ui_tar.name, 'pi_ui_version': ui_version, 'pi_tool_ui': tool_tar.name,
                      'pi_ui_sha256': ui_sha,
                      'pi_tool_ui_sha256': tool_sha, **result},
        'animation_enabled_at_candidate_start': f4,
        'single_pi_ui_copy': True,
        'no_pi_tui_copy': True,
        'production_rollback': {'pi_tool_ui': old_tool, 'pi_ui': old_ui, **old, 'starts': True},
        'candidate_starts': True,
        'level1_rollback_starts': True,
        'passed': True,
    }
    out = Path(os.environ.get('PI_VIEWPORT_EVIDENCE', str(repo / f'docs/evidence/viewport-package-smoke-{version}.json')))
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
