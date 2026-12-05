import hashlib
import json
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess
import tarfile
import tempfile
import termios
import time
import fcntl

pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要显式 PI_BIN'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
expected = os.environ.get('PI_EXPECT_VERSION')
assert expected is None or version == expected, (version, expected)
assert version in ('1.7.0', '1.8.0'), version

workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
provider = repo / 'tests/pty/bash-hot-provider.ts'
a0 = os.environ['A0_PACKAGE']
a1 = os.environ['A1_PACKAGE']
a0_ui = os.environ.get('A0_UI', '@jackice/pi-ui@0.10.1')
a1_ui = os.environ['A1_UI']
runs = int(os.environ.get('LAYOUT_AB_RUNS', '30'))
warmup = 5
assert runs >= 10, f'至少需要 10 个有效 hot 样本/变体，当前 LAYOUT_AB_RUNS={runs}'
hot_timeout = float(os.environ.get('LAYOUT_AB_HOT_TIMEOUT', '20'))


def median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 == 1 else (ordered[middle - 1] + ordered[middle]) / 2


def p95(values):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(0.95 * len(ordered) + 0.999999) - 1)]


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_package(spec, dest):
    candidate = Path(spec).expanduser()
    if candidate.is_file():
        return candidate.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(['npm', 'pack', '--json', '--pack-destination', str(dest), spec],
                               capture_output=True, text=True, check=True)
    packed = json.loads(completed.stdout)
    assert packed, completed.stderr
    return dest / packed[0]['filename']


def artifact_info(spec, dest):
    path = resolve_package(spec, dest)
    with tarfile.open(path, 'r:gz') as archive:
        manifest = json.load(archive.extractfile('package/package.json'))
    return {
        'spec': spec,
        'tarball': str(path),
        'name': manifest.get('name'),
        'version': manifest.get('version'),
        'sha256': sha256_file(path),
    }


def install(work, packages):
    work.mkdir(parents=True, exist_ok=True)
    (work / 'package.json').write_text('{"name":"layout-ab","private":true}')
    subprocess.run(['npm', 'install', '--legacy-peer-deps', '--ignore-scripts', '--no-audit', '--no-fund',
                    *[str(item) for item in packages]], cwd=work, capture_output=True, text=True, check=True)


class Session:
    def __init__(self, root, name, package):
        self.name = name
        self.work = root / name
        agent = self.work / 'agent'
        agent.mkdir(parents=True, exist_ok=True)
        (agent / 'settings.json').write_text(json.dumps({
            'packages': [str(package)],
            'toolUi': {'enabled': True, 'tools': {'bash': {'enabled': True, 'layout': 'omp'}}},
        }))
        env = dict(PATH=os.environ['PATH'], HOME=str(self.work), TERM='xterm-256color', PI_TELEMETRY='0',
                   PI_CODING_AGENT_DIR=str(agent), PI_HOT_COUNT=str(warmup + runs),
                   PI_TOOL_UI_PROBE_LOG=str(self.work / 'events.jsonl'))
        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 100, 0, 0))
        self.started = time.perf_counter()
        self.process = subprocess.Popen(
            [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
             '-e', str(provider), '--model', 'tool-ui-hot/local', '--tools', 'bash'],
            stdin=slave, stdout=slave, stderr=slave, cwd=self.work, env=env)
        os.close(slave)
        self.output = bytearray()
        self.startup_ms = None
        self.rss_mib = None

    def read_until(self, needle, deadline):
        while time.monotonic() < deadline:
            if needle in self.output:
                return True
            if select.select([self.master], [], [], 0.02)[0]:
                try:
                    chunk = os.read(self.master, 65536)
                except OSError:
                    chunk = b''
                if not chunk:
                    break
                self.output.extend(chunk)
        return needle in self.output

    def drain(self):
        while select.select([self.master], [], [], 0)[0]:
            try:
                chunk = os.read(self.master, 65536)
            except OSError:
                break
            if not chunk:
                break
            self.output.extend(chunk)

    def wait_ready(self):
        assert self.read_until(b'Press ctrl+o', time.monotonic() + 20), \
            (self.name, self.output[-1500:].decode(errors='replace'))
        self.startup_ms = (time.perf_counter() - self.started) * 1000
        time.sleep(0.4)
        self.drain()
        rss_kb = int(subprocess.run(['ps', '-o', 'rss=', '-p', str(self.process.pid)],
                                    capture_output=True, text=True, check=True).stdout.strip())
        self.rss_mib = rss_kb / 1024

    def hot(self, index):
        self.output.clear()
        begin = time.perf_counter()
        os.write(self.master, f'run {index}\r'.encode())
        marker = f'HOTMARK_{index}'.encode()
        if not self.read_until(marker, time.monotonic() + hot_timeout):
            raise TimeoutError((self.name, index, self.output[-1500:].decode(errors='replace')))
        return (time.perf_counter() - begin) * 1000

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=5)
        try:
            os.close(self.master)
        except OSError:
            pass


def order_for(index):
    return ('A0', 'A1') if index % 2 == 0 else ('A1', 'A0')


with tempfile.TemporaryDirectory(prefix='pi-layout-ab-') as directory:
    root = Path(directory)
    packs = root / 'packs'
    artifacts = {
        'A0': {'toolUi': artifact_info(a0, packs), 'piUi': artifact_info(a0_ui, packs)},
        'A1': {'toolUi': artifact_info(a1, packs), 'piUi': artifact_info(a1_ui, packs)},
    }
    assert artifacts['A0']['toolUi']['version'] == '1.2.6', artifacts['A0']['toolUi']
    assert artifacts['A0']['piUi']['version'] == '0.10.1', artifacts['A0']['piUi']

    install_dirs = {}
    for name in ('A0', 'A1'):
        work = root / name
        install(work, [artifacts[name][key]['tarball'] for key in ('toolUi', 'piUi')])
        install_dirs[name] = work / 'node_modules/@jackice/pi-tool-ui'
        if name == 'A0':
            import shutil
            nested = install_dirs[name] / 'node_modules/@jackice/pi-ui'
            if nested.exists():
                shutil.rmtree(nested)
            shutil.copytree(work / 'node_modules/@jackice/pi-ui', nested, symlinks=False)

    sessions = {}
    samples = {name: [] for name in ('A0', 'A1')}
    try:
        for name in ('A0', 'A1'):
            sessions[name] = Session(root, name, install_dirs[name])
            sessions[name].wait_ready()

        # 5 warmup rounds are discarded; each round alternates A0/A1 and flips order.
        for index in range(warmup):
            for name in order_for(index):
                sessions[name].hot(index)

        # Measured rounds keep the same alternating order, flipped every round.
        for round_index in range(runs):
            for name in order_for(round_index):
                samples[name].append(sessions[name].hot(warmup + round_index))
    finally:
        for session in sessions.values():
            session.close()

    report = {}
    for name in ('A0', 'A1'):
        measured = samples[name]
        assert len(measured) >= 10, (name, len(measured))
        report[name] = {
            'startup_ms': sessions[name].startup_ms,
            'rss_mib': sessions[name].rss_mib,
            'median': median(measured),
            'p95': p95(measured),
            'attempts': runs,
            'warmup': warmup,
            'valid_samples': len(measured),
            'invalid_samples': runs - len(measured),
            'samples': measured,
        }
    for key in ('median', 'p95', 'startup_ms', 'rss_mib'):
        report['A1'][f'{key}_delta_pct_vs_A0'] = \
            ((report['A1'][key] - report['A0'][key]) / report['A0'][key]) * 100
    gate = {
        'hot_p95_within_5pct': report['A1']['p95_delta_pct_vs_A0'] <= 5,
        'startup_rss_within_2mib': report['A1']['rss_mib'] - report['A0']['rss_mib'] <= 2,
    }
    evidence = repo / f'docs/evidence/card-layout/performance-ab-{version}.json'
    evidence.write_text(json.dumps({
        'schemaVersion': 1,
        'gate': 'A-H5-performance',
        'host': version,
        'runs': runs,
        'warmup': warmup,
        'interleaved': True,
        'interleave_order': '每轮交替 A0/A1；偶数轮 A0→A1，奇数轮 A1→A0',
        'a0': str(a0),
        'a1': str(a1),
        'a0_ui': str(a0_ui),
        'a1_ui': str(a1_ui),
        'artifacts': artifacts,
        'variants': {**report, 'gate': gate},
    }, ensure_ascii=False, indent=2) + '\n')

    for name in ('A0', 'A1'):
        print(json.dumps({key: report[name][key] for key in
                          ('median', 'p95', 'startup_ms', 'rss_mib', 'valid_samples', 'invalid_samples')},
                         ensure_ascii=False))
    print(json.dumps(gate, ensure_ascii=False))
    if all(gate.values()):
        print(f'PASS {version} interleaved=true hot_p95_within_5pct '
              f'(delta={report["A1"]["p95_delta_pct_vs_A0"]:+.2f}%) '
              f'startup_rss_within_2mib (delta={report["A1"]["rss_mib"] - report["A0"]["rss_mib"]:+.2f} MiB)')
    else:
        print(f'FAIL {version} {json.dumps(gate, ensure_ascii=False)}')
        raise SystemExit(1)
