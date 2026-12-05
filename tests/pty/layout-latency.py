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
assert pi, '需要显式 PI_BIN'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
expected = os.environ.get('PI_EXPECT_VERSION')
assert expected is None or version == expected, (version, expected)
assert version in ('1.7.0', '1.8.0'), f'不支持的 Pi 版本: {version}'
repo = Path(__file__).resolve().parents[3] / 'pi-tool-ui'
runs = int(os.environ.get('LAYOUT_LATENCY_RUNS', '100'))


def median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 == 1 else (ordered[middle - 1] + ordered[middle]) / 2


def p95(values):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(0.95 * len(ordered) + 0.999999) - 1)]


def pack(spec, dest):
    data = json.loads(subprocess.run(['npm', 'pack', '--json', '--pack-destination', str(dest), spec],
                                     capture_output=True, text=True, check=True).stdout)[0]
    return dest / data['filename']


def install(work, tarballs):
    work.mkdir(parents=True, exist_ok=True)
    (work / 'package.json').write_text('{"name":"latency","private":true}')
    subprocess.run(['npm', 'install', '--legacy-peer-deps', '--ignore-scripts', '--no-audit', '--no-fund',
                    *map(str, tarballs)], cwd=work, capture_output=True, text=True, check=True)


def settings_for(variant):
    return {
        'packages': [] if variant['package'] is None else [str(variant['package'])],
        'toolUi': {'enabled': variant['package'] is not None, 'tools': {
            'bash': {'enabled': True, 'layout': variant['layout']},
        }},
    }


def measure(root, variant):
    work = root / 'runs' / variant['name']
    if not work.exists():
        work.mkdir(parents=True)
        agent = work / 'agent'
        agent.mkdir()
        (agent / 'settings.json').write_text(json.dumps(settings_for(variant)))
    agent = work / 'agent'
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 100, 0, 0))
    env = dict(PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent), PI_BASH_CASE='latency', PI_TOOL_UI_PROBE_LOG=str(work / 'events.jsonl'),
               PI_TOOL_UI_PROBE_RENDER='0')
    process = subprocess.Popen([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
                                '-e', str(repo / 'tests/pty/bash-cases-provider.ts'),
                                '--model', 'tool-ui-probe/local', '--tools', 'bash'],
                               stdin=slave, stdout=slave, stderr=slave, cwd=work, env=env)
    os.close(slave)
    output = bytearray()
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and b'Press ctrl+o' not in output:
            if select.select([master], [], [], 0.02)[0]:
                output.extend(os.read(master, 65536))
        assert b'Press ctrl+o' in output, output[-1500:].decode(errors='replace')
        time.sleep(0.1)
        start = time.perf_counter()
        os.write(master, b'Run\r')
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and b'LATENCY_OK' not in output:
            if select.select([master], [], [], 0.02)[0]:
                output.extend(os.read(master, 65536))
        assert b'LATENCY_OK' in output, output[-1500:].decode(errors='replace')
        return (time.perf_counter() - start) * 1000
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)


with tempfile.TemporaryDirectory(prefix='pi-layout-latency-') as directory:
    root = Path(directory)
    packs = root / 'packs'
    packs.mkdir()
    b_dir = root / 'b'
    c_dir = root / 'c'
    install(b_dir, [pack('@jackice/pi-tool-ui@1.1.1', packs), pack('@jackice/pi-ui@0.8.1', packs)])
    install(c_dir, [pack('@jackice/pi-tool-ui@1.2.1', packs), pack('@jackice/pi-ui@0.9.0', packs)])
    variants = [
        {'name': 'A-native', 'package': None, 'layout': None},
        {'name': 'B-1.1.1-legacy', 'package': Path(os.environ['LAYOUT_B_PACKAGE']) if os.environ.get('LAYOUT_B_PACKAGE') else b_dir / 'node_modules/@jackice/pi-tool-ui', 'layout': None},
        {'name': 'C-1.2.1-legacy', 'package': Path(os.environ['LAYOUT_C_PACKAGE']) if os.environ.get('LAYOUT_C_PACKAGE') else c_dir / 'node_modules/@jackice/pi-tool-ui', 'layout': None},
        {'name': 'C-1.2.1-omp', 'package': Path(os.environ['LAYOUT_C_PACKAGE']) if os.environ.get('LAYOUT_C_PACKAGE') else c_dir / 'node_modules/@jackice/pi-tool-ui', 'layout': 'omp'},
        {'name': 'C-1.2.1-omp-nohighlight', 'package': Path(os.environ['LAYOUT_C_PACKAGE']) if os.environ.get('LAYOUT_C_PACKAGE') else c_dir / 'node_modules/@jackice/pi-tool-ui', 'layout': 'omp', 'highlight': False},
        *([{'name': 'B-1.1.1-ui0.9', 'package': Path(os.environ['LAYOUT_B09_PACKAGE']), 'layout': None}] if os.environ.get('LAYOUT_B09_PACKAGE') else []),
        *([{'name': 'C-1.2.1-ui0.8', 'package': Path(os.environ['LAYOUT_C08_PACKAGE']), 'layout': None}] if os.environ.get('LAYOUT_C08_PACKAGE') else []),
    ]
    samples = {variant['name']: [] for variant in variants}
    for index in range(runs):
        order = variants if index % 2 == 0 else list(reversed(variants))
        for variant in order:
            try:
                samples[variant['name']].append(measure(root, variant))
            except AssertionError:
                samples[variant['name']].append(None)
    report = {}
    for variant in variants:
        name = variant['name']
        values = [value for value in samples[name] if value is not None]
        assert len(values) >= runs * 0.95, (name, len(values), samples[name])
        report[name] = {
            'input_to_visible_ms_median': median(values),
            'input_to_visible_ms_p95': p95(values),
            'samples': len(values),
            'failures': runs - len(values),
        }
    for name in ('C-1.2.1-legacy', 'C-1.2.1-omp'):
        report[name]['delta_p95_vs_B'] = report[name]['input_to_visible_ms_p95'] - report['B-1.1.1-legacy']['input_to_visible_ms_p95']
    evidence = repo / 'docs/evidence/layout-latency.json'
    evidence.write_text(json.dumps({
        'id': 'G5-Perf/ptY-input-visible',
        'status': 'partial',
        'host': version,
        'runs': runs,
        'variants': report,
        'notes': ['Time from prompt submit to LATENCY_OK visible; includes faux model and bash execution', 'A/B/C share the same fixture and injection'],
    }, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({name: {key: report[name][key] for key in ('input_to_visible_ms_median', 'input_to_visible_ms_p95', 'samples', 'failures')} for name in report}, ensure_ascii=False))
