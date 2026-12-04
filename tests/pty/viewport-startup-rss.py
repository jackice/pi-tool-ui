import json
import os
from pathlib import Path
import pty
import select
import re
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


SAMPLES = int(os.environ.get('PI_RSS_SAMPLES', '20'))
DISCARD = int(os.environ.get('PI_RSS_DISCARD', '2'))


def median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 == 1 else (ordered[middle - 1] + ordered[middle]) / 2


def npm_pack(root: Path, destination: Path) -> str:
    result = subprocess.run(
        ['npm', 'pack', '--json', '--pack-destination', str(destination)],
        cwd=root, capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)[0]['filename']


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
    return destination / npm_pack(staging, destination)


def install(root: Path, spec: list[str]) -> Path:
    root.mkdir()
    env = dict(PATH=os.environ['PATH'], HOME=str(root), npm_config_cache=str(root / 'npm-cache'), TERM='xterm-256color')
    subprocess.run(
        ['npm', 'install', '--legacy-peer-deps', '--ignore-scripts', '--no-audit', '--no-fund',
         '--fetch-retries=2', '--fetch-timeout=30000', *spec],
        cwd=root, env=env, capture_output=True, text=True, check=True,
    )
    return root / 'node_modules/@jackice/pi-tool-ui'


def measure(root: Path, name: str, package_path: Path | None, enabled: bool, stable: bool) -> dict:
    work = root / name
    if not work.exists():
        work.mkdir()
        agent = work / 'agent'
        agent.mkdir()
        settings = {'packages': [str(package_path)] if package_path is not None else []}
        if enabled:
            settings['toolUi'] = {
                'enabled': True,
                'tools': {'write': {'enabled': True, 'layout': 'omp', 'stableStreamingViewport': stable}},
            }
        (agent / 'settings.json').write_text(json.dumps(settings))
    agent = work / 'agent'
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 100, 0, 0))
    env = dict(
        PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent), NODE_OPTIONS='--expose-gc',
    )
    start = time.perf_counter()
    process = subprocess.Popen(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session', '-e', str(repo / 'tests/pty/rss-probe.ts')],
        stdin=slave, stdout=slave, stderr=slave, cwd=work, env=env,
    )
    os.close(slave)
    output = bytearray()
    ready_ms = None
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.02)[0]:
                output.extend(os.read(master, 65536))
                if b'ctrl+o' in output.lower():
                    ready_ms = (time.perf_counter() - start) * 1000
                    break
        assert ready_ms is not None, output[-2000:].decode(errors='replace')
        while select.select([master], [], [], 0)[0]:
            output.extend(os.read(master, 65536))
        time.sleep(8.0)
        rss_kb = int(subprocess.run(
            ['ps', '-o', 'rss=', '-p', str(process.pid)],
            capture_output=True, text=True, check=True,
        ).stdout.strip())
        footprint = None
        if shutil.which('vmmap'):
            summary = subprocess.run(
                ['vmmap', '-summary', str(process.pid)],
                capture_output=True, text=True,
            ).stdout
            match = re.search(r'Physical footprint:\s+([\d.]+)M', summary)
            if match:
                footprint = float(match.group(1))
        return {'startup_ms': ready_ms, 'rss_kb': rss_kb, 'footprint_mib': footprint}
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-viewport-startup-') as directory:
    root = Path(directory)
    packs = root / 'packs'
    packs.mkdir()
    ui_version = json.loads((ui_repo / 'package.json').read_text())['version']
    ui_tar = packs / npm_pack(ui_repo, packs)
    tool_tar = stage_candidate_pack(repo, packs, ui_version)
    original_tar = packs / npm_pack(repo, packs)

    baseline_path = install(root / 'baseline', ['@jackice/pi-tool-ui@1.2.5', '@jackice/pi-ui@0.9.2'])
    candidate_path = install(root / 'candidate', [str(tool_tar), str(ui_tar)])
    tool_only_path = install(root / 'tool-only', [str(original_tar), '@jackice/pi-ui@0.9.2'])

    groups = {
        'baseline': (baseline_path, True, False),
        'tool_only': (tool_only_path, True, False),
        'legacy': (candidate_path, True, False),
        'stable': (candidate_path, True, True),
    }
    samples = {name: [] for name in groups}
    for index in range(SAMPLES):
        order = (
            ['baseline', 'tool_only', 'legacy', 'stable']
            if index % 2 == 0
            else ['stable', 'legacy', 'tool_only', 'baseline']
        )
        for name in order:
            package_path, enabled, stable = groups[name]
            samples[name].append(measure(root, name, package_path, enabled, stable))

    report = {
        'pi_version': version,
        'pi_ui': '0.9.3-candidate',
        'metric': 'physical footprint after 3s idle + two explicit test GCs; RSS informational (vmmap + ps)',
        'discard': DISCARD,
        'groups': {},
    }
    for name, values in samples.items():
        values = values[DISCARD:]
        report['groups'][name] = {
            'startup_ms': median([item['startup_ms'] for item in values]),
            'rss_mib': median([item['rss_kb'] for item in values]) / 1024,
            'footprint_mib': median([item['footprint_mib'] for item in values if item['footprint_mib'] is not None]),
            'samples': len(values),
        }
    baseline = report['groups']['baseline']
    stable = report['groups']['stable']
    report['delta'] = {
        'startup_ms': stable['startup_ms'] - baseline['startup_ms'],
        'rss_mib': stable['rss_mib'] - baseline['rss_mib'],
        'footprint_mib': stable['footprint_mib'] - baseline['footprint_mib'],
    }
    report['budget'] = {'startup_delta_ms': 20, 'footprint_delta_mib': 2}
    report['passed'] = report['delta']['startup_ms'] <= 20 and report['delta']['footprint_mib'] <= 2
    out = repo / 'docs/evidence/viewport-startup-rss.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
    assert report['passed'], report
