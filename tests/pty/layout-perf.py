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
runs = int(os.environ.get('LAYOUT_PERF_RUNS', '20'))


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
    (work / 'package.json').write_text('{"name":"perf","private":true}')
    subprocess.run(['npm', 'install', '--legacy-peer-deps', '--ignore-scripts', '--no-audit', '--no-fund',
                    *map(str, tarballs)], cwd=work, capture_output=True, text=True, check=True)


def settings_for(variant):
    tools = {
        'bash': {'enabled': True, **({'layout': variant['layout']} if variant.get('layout') else {})},
        'write': {'enabled': True, **({'layout': variant['layout']} if variant.get('layout') else {})},
        'read': {'enabled': True, **({'layout': variant['layout']} if variant.get('layout') else {})},
    }
    return {
        'packages': [] if variant['package'] is None else [str(variant['package'])],
        'toolUi': {'enabled': variant['package'] is not None, 'tools': tools},
    }


def measure(root, variant):
    work = root / variant['name']
    if not work.exists():
        work.mkdir()
        agent = work / 'agent'
        agent.mkdir()
        (agent / 'settings.json').write_text(json.dumps(settings_for(variant)))
    agent = work / 'agent'
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 100, 0, 0))
    env = dict(PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
               PI_CODING_AGENT_DIR=str(agent))
    start = time.perf_counter()
    process = subprocess.Popen([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session'],
                               stdin=slave, stdout=slave, stderr=slave, cwd=work, env=env)
    os.close(slave)
    output = bytearray()
    ready_ms = None
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.02)[0]:
                output.extend(os.read(master, 65536))
                if b'Press ctrl+o' in output:
                    ready_ms = (time.perf_counter() - start) * 1000
                    break
        assert ready_ms is not None, output[-2000:].decode(errors='replace')
        time.sleep(0.4)
        while select.select([master], [], [], 0)[0]:
            output.extend(os.read(master, 65536))
        rss_kb = int(subprocess.run(['ps', '-o', 'rss=', '-p', str(process.pid)], capture_output=True, text=True,
                                    check=True).stdout.strip())
        return {'startup_ms': ready_ms, 'rss_kb': rss_kb}
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)


with tempfile.TemporaryDirectory(prefix='pi-layout-perf-') as directory:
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
        {'name': 'C-1.2.1-legacy', 'package': c_dir / 'node_modules/@jackice/pi-tool-ui', 'layout': None},
        {'name': 'C-1.2.1-omp', 'package': c_dir / 'node_modules/@jackice/pi-tool-ui', 'layout': 'omp'},
    ]
    samples = {variant['name']: [] for variant in variants}
    for index in range(runs):
        order = variants if index % 2 == 0 else list(reversed(variants))
        for variant in order:
            samples[variant['name']].append(measure(root, variant))
    report = {}
    for variant in variants:
        name = variant['name']
        report[name] = {
            'startup_ms_median': median([item['startup_ms'] for item in samples[name]]),
            'startup_ms_p95': p95([item['startup_ms'] for item in samples[name]]),
            'rss_mib_median': median([item['rss_kb'] for item in samples[name]]) / 1024,
            'samples': len(samples[name]),
            'raw': samples[name],
        }
    for name in ('B-1.1.1-legacy', 'C-1.2.1-legacy', 'C-1.2.1-omp'):
        report[name]['delta_startup_ms_vs_A'] = report[name]['startup_ms_median'] - report['A-native']['startup_ms_median']
        report[name]['delta_rss_mib_vs_A'] = report[name]['rss_mib_median'] - report['A-native']['rss_mib_median']
    for name in ('C-1.2.1-legacy', 'C-1.2.1-omp'):
        report[name]['delta_startup_ms_vs_B'] = report[name]['startup_ms_median'] - report['B-1.1.1-legacy']['startup_ms_median']
        report[name]['delta_rss_mib_vs_B'] = report[name]['rss_mib_median'] - report['B-1.1.1-legacy']['rss_mib_median']
    evidence = repo / 'docs/evidence/layout-performance.json'
    evidence.write_text(json.dumps({
        'id': 'G5-Perf/startup-rss',
        'status': 'partial',
        'host': {'pi': version, 'node': os.uname().machine, 'runs': runs},
        'variants': report,
        'notes': ['A/B/C startup and idle RSS only', 'Component bench in pi-ui docs/performance.md', 'PTY input latency and 1000-history retained heap still pending'],
    }, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({name: {key: report[name][key] for key in ('startup_ms_median', 'startup_ms_p95', 'rss_mib_median')} for name in report}, ensure_ascii=False))
