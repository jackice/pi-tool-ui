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
count = int(os.environ.get('PI_HOT_COUNT', '110'))
warmup = 10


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
    (work / 'package.json').write_text('{"name":"hot","private":true}')
    subprocess.run(['npm', 'install', '--legacy-peer-deps', '--ignore-scripts', '--no-audit', '--no-fund',
                    *map(str, tarballs)], cwd=work, capture_output=True, text=True, check=True)


def measure(root, variant):
    work = root / variant['name']
    work.mkdir(exist_ok=True)
    agent = work / 'agent'
    agent.mkdir(exist_ok=True)
    tools = {
        'bash': {'enabled': True, **({'layout': variant['layout']} if variant.get('layout') else {})},
    }
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [] if variant['package'] is None else [str(variant['package'])],
        'toolUi': {'enabled': variant['package'] is not None, 'tools': tools},
    }))
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 100, 0, 0))
    env = dict(PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent), PI_HOT_COUNT=str(count))
    process = subprocess.Popen([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
                                '-e', str(repo / 'tests/pty/bash-hot-provider.ts'),
                                '--model', 'tool-ui-hot/local', '--tools', 'bash'],
                               stdin=slave, stdout=slave, stderr=slave, cwd=work, env=env)
    os.close(slave)
    output = bytearray()
    samples = []
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and b'Press ctrl+o' not in output:
            if select.select([master], [], [], 0.02)[0]:
                output.extend(os.read(master, 65536))
        assert b'Press ctrl+o' in output, output[-1500:].decode(errors='replace')
        for index in range(count):
            start = time.perf_counter()
            os.write(master, f'run {index}\r'.encode())
            marker = f'HOTMARK_{index}'.encode()
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and marker not in output:
                if select.select([master], [], [], 0.02)[0]:
                    output.extend(os.read(master, 65536))
            assert marker in output, (index, output[-1000:].decode(errors='replace'))
            samples.append((time.perf_counter() - start) * 1000)
            output.clear()
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)
    measured = samples[warmup:]
    return {
        'median': median(measured),
        'p95': p95(measured),
        'samples': len(measured),
        'raw': samples,
    }


with tempfile.TemporaryDirectory(prefix='pi-layout-hot-') as directory:
    root = Path(directory)
    packs = root / 'packs'
    packs.mkdir()
    b_dir = root / 'b'
    c_dir = root / 'c'
    install(b_dir, [pack('@jackice/pi-tool-ui@1.1.1', packs), pack('@jackice/pi-ui@0.8.1', packs)])
    install(c_dir, [pack('@jackice/pi-tool-ui@1.2.1', packs), pack('@jackice/pi-ui@0.9.0', packs)])
    variants = [
        {'name': 'A-native', 'package': None, 'layout': None},
        {'name': 'B-1.1.1-legacy', 'package': b_dir / 'node_modules/@jackice/pi-tool-ui', 'layout': None},
        {'name': 'C-candidate-legacy', 'package': Path(os.environ['LAYOUT_C_PACKAGE']) if os.environ.get('LAYOUT_C_PACKAGE') else c_dir / 'node_modules/@jackice/pi-tool-ui', 'layout': None},
        {'name': 'C-candidate-omp', 'package': Path(os.environ['LAYOUT_C_PACKAGE']) if os.environ.get('LAYOUT_C_PACKAGE') else c_dir / 'node_modules/@jackice/pi-tool-ui', 'layout': 'omp'},
    ]
    report = {}
    for variant in variants:
        report[variant['name']] = measure(root, variant)
    for name in ('C-candidate-legacy', 'C-candidate-omp'):
        report[name]['delta_p95_vs_B'] = report[name]['p95'] - report['B-1.1.1-legacy']['p95']
    evidence = repo / 'docs/evidence/layout-hot-latency.json'
    evidence.write_text(json.dumps({
        'id': 'G5-Perf/hot-input-visible',
        'status': 'partial',
        'host': version,
        'runs_per_process': count,
        'warmup': warmup,
        'variants': report,
        'notes': ['Single process per variant; first 10 calls discarded', 'Marker is unique per call'],
    }, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({name: {'median': report[name]['median'], 'p95': report[name]['p95'], 'samples': report[name]['samples']} for name in report}, ensure_ascii=False))
