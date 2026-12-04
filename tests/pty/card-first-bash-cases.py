import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess
import tempfile
import termios
import time

from screen import render
from terminal import capture_tui


pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要 Pi 1.6+'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
assert tuple(int(part) for part in version.split('.')[:2]) >= (1, 6), version
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
provider = repo / 'tests/pty/bash-cases-provider.ts'
abort = repo / 'tests/pty/bash-abort-extension.ts'


def capture_abort(command, env, work: Path) -> bytes:
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 60, 80, 0, 0))
    process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, cwd=work, env=env)
    os.close(slave)
    output = bytearray()
    try:
        deadline = time.monotonic() + 20
        while b'Operation aborted' not in output and time.monotonic() < deadline:
            if select.select([master], [], [], 0.2)[0]:
                try:
                    output.extend(os.read(master, 65536))
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
        assert b'Operation aborted' in output, output[-2500:].decode(errors='replace')
        time.sleep(0.5)
        while select.select([master], [], [], 0)[0]:
            output.extend(os.read(master, 65536))
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)
    return bytes(output)


def run(root: Path, case: str, abort_ms: int = 0) -> dict:
    work = root / case
    work.mkdir()
    agent = work / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text(json.dumps({
        'packages': [str(repo)],
        'toolUi': {'enabled': True, 'tools': {'bash': {'enabled': True, 'layout': 'omp', 'cardFirst': True}}},
    }))
    log = work / 'events.jsonl'
    env = dict(
        PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent), PI_BASH_CASE=case, PI_TOOL_UI_PROBE_LOG=str(log),
        PI_TOOL_UI_PROBE_RENDER='log',
    )
    command = [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
               '-e', str(provider)]
    if abort_ms > 0:
        env['PI_ABORT_AFTER_MS'] = str(abort_ms)
        command += ['-e', str(abort)]
    command += ['--model', 'tool-ui-probe/local', '--tools', 'bash', 'Run the local bash']
    if abort_ms > 0:
        output = capture_abort(command, env, work)
    else:
        output = capture_tui(command, env, work, b'BASH_DONE', b'BASH_DONE', rows=60, cols=80)
    events = [json.loads(line) for line in log.read_text().splitlines()]
    final = next((item for item in events if item.get('event') == 'result' and not item['partial']), None)
    return {
        'screen': '\n'.join(render(output, lines=60)),
        'raw': output.decode(errors='replace'),
        'content': '' if final is None else '\n'.join(block.get('text', '') for block in final['content'] if block.get('type') == 'text'),
        'error': True if final is None else final['error'],
        'runs': (work / 'count.txt').read_text().splitlines() if (work / 'count.txt').exists() else [],
    }


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-card-first-cases-') as directory:
    root = Path(directory)
    report = {'pi_version': version, 'cases': {}}

    ansi = run(root, 'ansi_rows')
    assert 'red' in ansi['screen'] and 'row 20' in ansi['screen'], (repr(ansi['content']), ansi['screen'][-800:])
    assert '╭' in ansi['screen'], ansi['screen'][-800:]
    report['cases']['ansi'] = {'card': True, 'ansi_content': '\x1b[31m' in ansi['content'], 'pty_raw_ansi': '\x1b[31m' in ansi['raw']}

    empty = run(root, 'empty')
    assert '╭' in empty['screen'], empty['screen'][-800:]
    assert empty['error'] is False
    report['cases']['empty'] = {'card': True, 'error': False}

    error = run(root, 'error')
    assert '╭' in error['screen'] and '✗' in error['screen'], error['screen'][-800:]
    assert error['error'] is True
    report['cases']['error'] = {'card': True, 'error': True}

    cancelled = run(root, 'risky_abort', abort_ms=500)
    assert '╭' in cancelled['screen'], cancelled['screen'][-800:]
    assert 'Operation aborted' in cancelled['screen'] or 'aborted' in cancelled['screen'].lower(), cancelled['screen'][-800:]
    assert not cancelled['runs'], cancelled['runs']
    report['cases']['cancel'] = {'card': True, 'aborted': True, 'runs': 0}

    report['passed'] = True
    out = repo / 'docs/evidence/card-first-bash-cases.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
