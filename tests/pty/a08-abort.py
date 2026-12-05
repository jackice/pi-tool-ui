import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import tempfile
import termios
import time

from screen import render

pi = os.environ.get('PI_BIN') or 'pi'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
expected = os.environ.get('PI_EXPECT_VERSION')
assert expected is None or version == expected, (version, expected)
repo = Path(__file__).resolve().parents[2]
provider = repo / 'tests/pty/a08-abort-provider.ts'

with tempfile.TemporaryDirectory(prefix='a08-abort-') as directory:
    root = Path(directory)
    agent = root / 'agent'
    agent.mkdir()
    (agent / 'settings.json').write_text('{}')
    env = dict(PATH=os.environ['PATH'], HOME=str(root), TERM='xterm-256color',
               PI_CODING_AGENT_DIR=str(agent), PI_TELEMETRY='0')
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 100, 0, 0))
    process = subprocess.Popen(
        [pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session', '-ne',
         '-e', str(provider), '--model', 'a08-abort/local', '--tools', 'bash', 'Run the abort fixture'],
        stdin=slave, stdout=slave, stderr=slave, cwd=root, env=env)
    os.close(slave)
    output = bytearray()

    def drain(seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            if not select.select([master], [], [], max(0.0, remaining))[0]:
                break
            try:
                output.extend(os.read(master, 65536))
            except OSError as error:
                if error.errno == errno.EIO:
                    return
                raise

    try:
        drain(3.0)
        os.write(master, b'\x03')
        drain(4.0)
        assert not (root / 'count.txt').exists(), 'abort 后命令仍执行'
        lines = [line.replace(str(root), '<ROOT>') for line in render(bytes(output), columns=100, lines=40)]
        text = '\n'.join(lines)
        report = {'schemaVersion': 1, 'host': version, 'cancelled': True, 'screen': lines}
        (repo / f'docs/evidence/card-layout/abort-{version}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({'host': version, 'cancelled': True}))
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        os.close(master)
print('A08_ABORT_PASS')
