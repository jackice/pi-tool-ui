"""H5E consumer A0/A1 comparison.

Each consumer runs against two isolated installs:

* A0 – published ``@jackice/pi-ui@0.10.1`` (npm tarball)
* A1 – pinned layout candidate tarball (default ``7670bf73…``)

The install directory copies the consumer sources and re-creates its
``node_modules`` with every entry symlinked except ``@jackice/pi-ui``, which is
extracted from the variant tarball.  Every round interleaves A0/A1 (alternating
order), so process-level noise cannot bias one variant.
"""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time

pi = os.environ.get('PI_BIN') or 'pi'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
expected = os.environ.get('PI_EXPECT_VERSION')
assert expected is None or version == expected, (version, expected)
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
observer = repo / 'tests/pty/card-layout-observer.ts'

CONSUMERS = {
    'ask': {
        'repo': workspace / 'pi-ask',
        'provider': 'tests/pty/ask-pad-provider.ts',
        'extension': 'src/index.ts',
        'model': 'ask-pad/local',
        'tool': 'ask-history',
        'marker': b'ASK_PAD_DONE',
    },
    'task': {
        'repo': workspace / 'pi-subagents',
        'provider': 'tests/pty/task-export-provider.ts',
        'extension': None,
        'model': 'task-export/local',
        'tool': 'task',
        'marker': b'TASK_EXPORT_DONE',
    },
}

VARIANTS = ('A0', 'A1')
runs = int(os.environ.get('CONSUMER_PERF_RUNS', '35'))
warmup = int(os.environ.get('CONSUMER_PERF_WARMUP', '5'))
assert runs - warmup >= 30, (runs, warmup)

A1_TARBALL = Path(os.environ.get(
    'PI_UI_A1_TARBALL',
    workspace / 'pi-ui/docs/evidence/artifacts/jackice-pi-ui-0.10.2.tgz',
)).resolve()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def pack_a0(cache: Path) -> Path:
    explicit = os.environ.get('PI_UI_A0_TARBALL')
    if explicit:
        return Path(explicit).resolve()
    tarball = cache / 'jackice-pi-ui-0.10.1.tgz'
    if tarball.is_file():
        return tarball
    cache.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ['npm', 'pack', '@jackice/pi-ui@0.10.1', '--silent'],
        cwd=cache, capture_output=True, text=True, check=True,
    )
    produced = cache / result.stdout.strip().splitlines()[-1]
    assert produced.is_file(), produced
    if produced != tarball:
        produced.rename(tarball)
    return tarball


def extract(tarball: Path, destination: Path) -> None:
    destination.mkdir(parents=True)
    subprocess.run(['tar', '-xzf', str(tarball), '-C', str(destination), '--strip-components=1'],
                   check=True)


def link_node_modules(source: Path, destination: Path) -> None:
    destination.mkdir()
    for entry in source.iterdir():
        if entry.name == '@jackice':
            scope = destination / '@jackice'
            scope.mkdir()
            for child in entry.iterdir():
                if child.name == 'pi-ui':
                    continue
                os.symlink(str(child), scope / child.name)
        else:
            os.symlink(str(entry), destination / entry.name)


def git(source: Path, *args: str) -> str:
    return subprocess.run(['git', '-C', str(source), *args], capture_output=True, text=True, check=True).stdout.strip()


def materialize_sources(consumer: str, variant: str, target: Path) -> None:
    """A0 uses the last committed (production) consumer source, A1 the migrated worktree."""
    source = CONSUMERS[consumer]['repo']
    if variant == 'A0':
        archive = target.parent / f'{consumer}-A0-src.tar'
        with archive.open('wb') as handle:
            subprocess.run(['git', '-C', str(source), 'archive', 'HEAD', 'src'], stdout=handle, check=True)
        subprocess.run(['tar', '-xf', str(archive), '-C', str(target)], check=True)
        archive.unlink()
    else:
        shutil.copytree(source / 'src', target / 'src')


def stage(consumer: str, variant: str, root: Path, ui_tarball: Path) -> Path:
    spec = CONSUMERS[consumer]
    source = spec['repo']
    target = root / f'{consumer}-{variant}'
    target.mkdir()
    materialize_sources(consumer, variant, target)
    provider = source / spec['provider']
    (target / provider.parent.relative_to(source)).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(provider, target / spec['provider'])
    if spec['extension'] is not None:
        assert (target / spec['extension']).is_file()
    (target / 'package.json').write_text(json.dumps({'type': 'module'}))
    link_node_modules(source / 'node_modules', target / 'node_modules')
    extract(ui_tarball, target / 'node_modules/@jackice/pi-ui')
    return target


def measure_once(consumer: str, spec: dict, install: Path, round_index: int) -> dict:
    with tempfile.TemporaryDirectory(prefix=f'perf-{consumer}-') as directory:
        root = Path(directory)
        agent = root / 'agent'
        agent.mkdir()
        (agent / 'settings.json').write_text(json.dumps({'outputPad': 1}))
        log = root / 'events.jsonl'
        env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color',
                   PI_CODING_AGENT_DIR=str(agent), PI_TELEMETRY='0', PI_TOOL_UI_PROBE_LOG=str(log))
        command = [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session', '-ne',
                   '-e', str(observer)]
        if spec['extension'] is not None:
            command += ['-e', str(install / spec['extension'])]
        command += ['-e', str(install / spec['provider']),
                    '--model', spec['model'], '--tools', spec['tool'], 'Run']
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 100, 0, 0))
        started = time.perf_counter()
        times0 = os.times()
        process = subprocess.Popen(
            command, stdin=slave, stdout=slave, stderr=slave, cwd=root, env=env)
        os.close(slave)
        output = bytearray()
        try:
            deadline = time.monotonic() + 20
            while spec['marker'] not in output and time.monotonic() < deadline:
                if select.select([master], [], [], 0.05)[0]:
                    output.extend(os.read(master, 65536))
            assert spec['marker'] in output, (consumer, install, bytes(output[-2000:]))
            startup = (time.perf_counter() - started) * 1000
            # The result card is rendered on the next frame after the tool marker;
            # let the host settle so render counters reflect the finished card.
            settle = time.monotonic() + 2
            while time.monotonic() < settle:
                if select.select([master], [], [], 0.02)[0]:
                    try:
                        output.extend(os.read(master, 65536))
                    except OSError:
                        break
                if log.exists() and 'render-result' in log.read_text():
                    break
            rss = int(subprocess.run(['ps', '-o', 'rss=', '-p', str(process.pid)],
                                     capture_output=True, text=True, check=True).stdout.strip()) / 1024
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            times1 = os.times()
            events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()] if log.exists() else []
            os.close(master)
        return {
            'round': round_index,
            'startupMs': startup,
            'rssMiB': rss,
            'cpuMs': ((times1.children_user - times0.children_user)
                      + (times1.children_system - times0.children_system)) * 1000,
            'renderCalls': sum(1 for item in events if item.get('event') == 'render-call'),
            'renderResults': sum(1 for item in events if item.get('event') == 'render-result'),
        }


def median(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def summarize(samples: list) -> dict:
    effective = samples[warmup:]
    return {
        'n': len(effective),
        'samples': effective,
        'startupMsMedian': median(item['startupMs'] for item in effective),
        'rssMiBMedian': median(item['rssMiB'] for item in effective),
        'cpuMsMedian': median(item['cpuMs'] for item in effective),
        'renderCallsMedian': median(item['renderCalls'] for item in effective),
        'renderResultsMedian': median(item['renderResults'] for item in effective),
    }


def main() -> int:
    assert A1_TARBALL.is_file(), A1_TARBALL
    with tempfile.TemporaryDirectory(prefix='consumer-perf-installs-') as base:
        base = Path(base)
        a0_tarball = pack_a0(repo / 'docs/evidence/card-layout/artifacts')
        tarballs = {'A0': a0_tarball, 'A1': A1_TARBALL}
        installations = {}
        candidate_versions = {}
        resolutions = {variant: {} for variant in VARIANTS}
        for consumer in CONSUMERS:
            for variant in VARIANTS:
                install = stage(consumer, variant, base, tarballs[variant])
                installations[(consumer, variant)] = install
                ui = install / 'node_modules/@jackice/pi-ui'
                candidate_versions[variant] = json.loads((ui / 'package.json').read_text())['version']
                resolutions[variant][consumer] = {
                    'version': candidate_versions[variant],
                    'tarballSha256': sha256(tarballs[variant]),
                    'entry': 'package/dist/index.js',
                    'entrySha256': sha256(ui / 'dist/index.js'),
                }
        consumer_sources = {}
        for consumer, spec in CONSUMERS.items():
            source = spec['repo']
            revision = git(source, 'rev-parse', 'HEAD')
            dirty = bool(git(source, 'status', '--porcelain', '--', 'src'))
            consumer_sources[consumer] = {
                'repo': str(source),
                'A0': {'revision': revision, 'source': 'HEAD'},
                'A1': {'revision': revision, 'source': 'worktree', 'worktreeDirty': dirty},
            }

        samples = {(consumer, variant): [] for consumer in CONSUMERS for variant in VARIANTS}
        for round_index in range(runs):
            variants = VARIANTS if round_index % 2 == 0 else tuple(reversed(VARIANTS))
            consumers = list(CONSUMERS) if round_index % 2 == 0 else list(reversed(CONSUMERS))
            for consumer in consumers:
                for variant in variants:
                    samples[(consumer, variant)].append(
                        measure_once(consumer, CONSUMERS[consumer], installations[(consumer, variant)], round_index))

        report = {
            'schemaVersion': 2,
            'host': version,
            'runs': runs - warmup,
            'warmup': warmup,
            'rounds': runs,
            'candidates': {
                'A0': {'version': candidate_versions['A0'], 'tarball': str(a0_tarball),
                       'sha256': sha256(a0_tarball)},
                'A1': {'version': candidate_versions['A1'], 'tarball': str(A1_TARBALL),
                       'sha256': sha256(A1_TARBALL)},
            },
            'consumerSources': consumer_sources,
            'resolutions': resolutions,
            'deltas': {},
            'cases': {variant: {} for variant in VARIANTS},
        }
        for consumer in CONSUMERS:
            for variant in VARIANTS:
                report['cases'][variant][consumer] = summarize(samples[(consumer, variant)])
        for consumer in CONSUMERS:
            a0 = report['cases']['A0'][consumer]
            a1 = report['cases']['A1'][consumer]
            report['deltas'][consumer] = {
                'startupMsPct': (a1['startupMsMedian'] - a0['startupMsMedian']) / a0['startupMsMedian'] * 100,
                'rssMiBPct': (a1['rssMiBMedian'] - a0['rssMiBMedian']) / a0['rssMiBMedian'] * 100,
                'cpuMsPct': (a1['cpuMsMedian'] - a0['cpuMsMedian']) / a0['cpuMsMedian'] * 100,
            }

        for variant in VARIANTS:
            for consumer in CONSUMERS:
                case = report['cases'][variant][consumer]
                assert case['n'] >= 30, (variant, consumer, case['n'])

    out = repo / f'docs/evidence/card-layout/consumer-performance-{version}.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    summary = {variant: {consumer: {
        'rssMiB': data['rssMiBMedian'],
        'startupMs': data['startupMsMedian'],
        'cpuMs': data['cpuMsMedian'],
        'renderCalls': data['renderCallsMedian'],
        'renderResults': data['renderResultsMedian'],
    } for consumer, data in report['cases'][variant].items()} for variant in VARIANTS}
    print(json.dumps({'candidates': {k: v['sha256'] for k, v in report['candidates'].items()},
                      'cases': summary}, ensure_ascii=False))
    print('CONSUMER_PERF_PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
