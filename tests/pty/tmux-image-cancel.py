#!/usr/bin/env python3
"""Exercise keyboard cancellation between Kitty chunks through a real PTY."""

import argparse
import base64
import fcntl
import json
import os
import pty
import re
import select
import shlex
import shutil
import struct
import subprocess
import termios
import tempfile
import time
from pathlib import Path

from tmux_image_fixture import png_fixture


def build_program(prototype: Path) -> str:
    source = prototype / 'packages/tui/src'
    terminal = json.dumps((source / 'terminal.ts').as_uri())
    graphics = json.dumps((source / 'tmux-image-frame.ts').as_uri())
    first_png = base64.b64encode(png_fixture()).decode()
    second_png = base64.b64encode(png_fixture(reverse=True)).decode()
    # The payload is only inspected for its PNG header by the host test. Kitty
    # is deliberately not asked to decode this synthetic stream in this PTY probe.
    large = first_png[:-4].ljust(256 * 1024, 'A')
    program = f"""
        import {{ ProcessTerminal }} from {terminal};
        import {{ TmuxImageFrame }} from {graphics};
        const frame = TmuxImageFrame.forPane('%0');
        const terminal = new ProcessTerminal();
        const first = frame.create({json.dumps(large)}, 4);
        const second = frame.create({json.dumps(second_png)}, 4);
        const write = (data) => terminal.write(data);
        let cancelled = false;
        process.stdin.on('data', (data) => {{
            if (!data.toString().includes('cancel')) return;
            cancelled = true;
            frame.beforeFrame(['collapsed'], write);
            frame.afterFrame(write);
            setTimeout(() => {{
                process.stderr.write('TMUX_IMAGE_CANCEL_MISSED\\n');
                process.exit(2);
            }}, 1000).unref();
        }});
        frame.beforeFrame(first.render(4), write, () => {{
            if (!cancelled) return;
                frame.beforeFrame(second.render(4), write, () => {{
                    setImmediate(() => {{
                        process.stderr.write('TMUX_IMAGE_CANCEL_DONE\\n');
                        process.exit(0);
                    }});
                }});
        }});
    """

    return program


def verify_output(output: bytearray, sent_cancel: bool, child_status: int, host: str) -> dict:
    assert sent_cancel, 'did not send cancellation after first chunk'
    assert child_status == 0, f'cancel probe process exited {child_status}'
    commands = list(re.finditer(rb'a=t,f=100,i=(\d+),q=2,m=(\d+);', output))
    abort = re.search(rb'a=d,d=I,i=(\d+),q=2;', output)
    assert len(commands) >= 2, f'expected cancelled upload and next image upload, got {len(commands)}'
    assert abort, 'missing targeted delete to abort the incomplete upload'
    first_id = commands[0].group(1)
    second_id = next(match.group(1) for match in commands if match.group(1) != first_id)
    assert abort.group(1) == first_id, 'abort must target the active upload ID'
    second_start = next(match.start() for match in commands if match.group(1) == second_id)
    assert abort.start() < second_start, 'the abort must precede the next image upload'
    assert not re.search(bytes.fromhex('1b5f47') + rb'q=2,m=0;', output), \
        'the cancelled upload unexpectedly sent a continuation final chunk'
    placement = re.search(rb'a=p,U=1,i=' + re.escape(second_id) + rb',', output)
    actions = re.findall(rb'a=([tpd])', output)
    assert placement, f'the second image must be placed after its upload; actions={actions}'
    return {
        'host': host,
        'cancel_received_during_upload': sent_cancel,
        'first_image_id': int(first_id),
        'targeted_abort_before_next_image': True,
        'second_image_uploaded_and_placed': True,
        'first_image_final_chunk_sent': False,
        'bytes_captured': len(output),
    }


def run(prototype: Path) -> dict:
    program = build_program(prototype)
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 80, 0, 0))
    child = subprocess.Popen([shutil.which('node'), '--input-type=module', '-e', program],
                             stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    os.close(slave)
    output = bytearray()
    sent_cancel = False
    deadline = time.monotonic() + 10
    try:
        while time.monotonic() < deadline and child.poll() is None:
            ready, _, _ = select.select([master], [], [], 0.1)
            if ready:
                try:
                    output.extend(os.read(master, 65536))
                except OSError:
                    break
            if not sent_cancel and b'a=t,f=100,' in output and b'm=1;' in output:
                os.write(master, b'cancel\n')
                sent_cancel = True
            if b'TMUX_IMAGE_CANCEL_DONE\n' in output:
                break
        if child.poll() is None:
            child.wait(timeout=2)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=2)
        os.close(master)

    return verify_output(output, sent_cancel, child.returncode,
                         'Pi image frame + ProcessTerminal + real PTY input')


def run_real_tmux(prototype: Path) -> dict:
    binary = shutil.which('tmux')
    assert binary, 'tmux is required for the real tmux cancellation probe'
    node = shutil.which('node')
    program = build_program(prototype)
    with tempfile.TemporaryDirectory(prefix='pi-img-cancel-', dir='/tmp') as directory:
        root = Path(directory)
        program_path = root / 'probe.mjs'
        program_path.write_text(program)
        socket = str(root / 'tmux.sock')
        env = {'PATH': os.environ['PATH'], 'HOME': directory, 'TERM': 'xterm-256color', 'LC_ALL': 'en_US.UTF-8'}

        def tmux(*args, check=True):
            result = subprocess.run([binary, '-S', socket, *args], cwd=root, env=env,
                                   capture_output=True, check=False, timeout=5)
            if check and result.returncode:
                raise RuntimeError(result.stderr.decode(errors='replace').strip() or f'tmux exited {result.returncode}')
            return result.stdout

        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 80, 0, 0))
        client = None
        output = bytearray()
        sent_cancel = False
        try:
            command = 'exec ' + shlex.join([node, str(program_path)])
            tmux('-f', '/dev/null', 'new-session', '-d', '-s', 'probe', '-x', '80', '-y', '24',
                 '/bin/sh', '-lc', command)
            tmux('set-option', '-g', 'allow-passthrough', 'on')
            pane = tmux('display-message', '-pt', 'probe:0.0', '#{pane_id}').decode().strip()
            client = subprocess.Popen([binary, '-S', socket, '-u', '-T', 'RGB', 'attach-session', '-t', 'probe'],
                                      env=env, cwd=root, stdin=slave, stdout=slave, stderr=slave,
                                      start_new_session=True)
            os.close(slave)
            slave = None
            deadline = time.monotonic() + 5
            while not tmux('list-clients', '-F', '#{client_name}'):
                assert client.poll() is None and time.monotonic() < deadline, 'tmux client did not attach'
                time.sleep(0.02)

            first_chunk = b'a=t,f=100,'
            deadline = time.monotonic() + 8
            while first_chunk not in output and time.monotonic() < deadline:
                ready, _, _ = select.select([master], [], [], 0.1)
                if ready:
                    try:
                        output.extend(os.read(master, 65536))
                    except OSError:
                        break
            assert first_chunk in output, 'real tmux did not forward the first Kitty chunk'
            assert b'm=1;' in output, 'the forwarded first chunk must declare continuation'
            tmux('send-keys', '-t', pane, '-l', 'cancel')
            tmux('send-keys', '-t', pane, 'Enter')
            done = b'TMUX_IMAGE_CANCEL_DONE'
            deadline = time.monotonic() + 8
            while done not in output and time.monotonic() < deadline:
                ready, _, _ = select.select([master], [], [], 0.1)
                if ready:
                    try:
                        output.extend(os.read(master, 65536))
                    except OSError:
                        break
            sent_cancel = True
            if client.poll() is None:
                client.wait(timeout=3)
            return verify_output(output, sent_cancel, client.returncode or 0,
                                 f'Pi image frame through real tmux {tmux("-V").decode().strip()} and outer PTY')
        finally:
            tmux('kill-server', check=False)
            if client is not None and client.poll() is None:
                client.terminate()
                client.wait(timeout=5)
            if slave is not None:
                os.close(slave)
            os.close(master)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prototype', required=True, type=Path)
    parser.add_argument('--real-tmux', action='store_true')
    args = parser.parse_args()
    result = run_real_tmux(args.prototype.resolve()) if args.real_tmux else run(args.prototype.resolve())
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
