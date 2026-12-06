"""Check real tmux forwarding with a synthetic PTY client and an isolated socket."""

import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import shlex
import shutil
import struct
import sys
import subprocess
import tempfile
import termios
import time


def read_available(master, seconds):
    output = bytearray()
    deadline = time.monotonic() + seconds
    while (remaining := deadline - time.monotonic()) > 0:
        if not select.select([master], [], [], remaining)[0]:
            break
        try:
            data = os.read(master, 65536)
        except OSError as error:
            if error.errno != errno.EIO:
                raise
            break
        if not data:
            break
        output.extend(data)
    return bytes(output)


def main():
    tmux = shutil.which('tmux')
    if not tmux:
        raise SystemExit('tmux is required')
    env = {'PATH': os.environ['PATH'], 'TERM': 'xterm-256color'}
    version = subprocess.check_output([tmux, '-V'], env=env, text=True).strip()
    with tempfile.TemporaryDirectory(prefix='pi-img-', dir='/tmp') as directory:
        env['HOME'] = directory
        socket = str(Path(directory) / 'tmux.sock')

        def run(*args, check=True):
            return subprocess.run(
                [tmux, '-S', socket, *args], env=env, cwd=directory,
                check=check, capture_output=True, text=True, timeout=5,
            ).stdout.strip()

        master, slave = pty.openpty()
        client = None
        try:
            run('-f', '/dev/null', 'new-session', '-d', '-s', 'probe', '-n', 'shown',
                'env TERM=tmux-256color /bin/sh')
            run('new-window', '-d', '-t', 'probe:', '-n', 'hidden', 'env TERM=tmux-256color /bin/sh')
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 100, 0, 0))
            client = subprocess.Popen(
                [tmux, '-u', '-S', socket, '-T', 'RGB', 'attach-session', '-t', 'probe'], env=env, cwd=directory,
                stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
            )
            os.close(slave)
            slave = None
            deadline = time.monotonic() + 4
            while not run('list-clients', '-F', '#{client_name}'):
                assert client.poll() is None, 'tmux client exited before attaching'
                assert time.monotonic() < deadline, 'tmux client did not attach'
                read_available(master, 0.05)

            run('set-option', '-g', 'allow-passthrough', 'on')
            run('set-option', '-p', '-t', 'probe:shown.0', 'allow-passthrough', 'off')
            observed = []

            def scenario(name, window, expected_option, marker, forwarded):
                pane = f'probe:{window}.0'
                option = run('show-options', '-Apqv', '-t', pane, 'allow-passthrough')
                assert option == expected_option, (name, option)
                # The harmless Kitty query is observed as bytes by the synthetic client.
                # An independent file confirms the pane executed it even when hidden.
                apc = f'\x1b_Ga=q,q=2,i={marker},s=1,v=1,f=24;AAAA\x1b\\'.encode()
                dcs = b'\x1bPtmux;' + apc.replace(b'\x1b', b'\x1b\x1b') + b'\x1b\\'
                literal = ''.join(f'\\{byte:03o}' for byte in dcs)
                ack = Path(directory) / f'ack-{marker}'
                run('send-keys', '-t', pane, '-l', f"printf '{literal}'; : > {ack.name}")
                run('send-keys', '-t', pane, 'Enter')
                deadline = time.monotonic() + 3
                output = bytearray()
                while not ack.is_file() and time.monotonic() < deadline:
                    output.extend(read_available(master, 0.05))
                assert ack.is_file(), f'pane did not execute probe: {name}'
                output.extend(read_available(master, 0.3))
                count = output.count(apc)
                assert count == int(forwarded), (name, count)
                observed.append({'scenario': name, 'effective_option': option, 'forwarded_apc': count})

            scenario('visible-pane-override-off', 'shown', 'off', 811, False)
            run('set-option', '-pu', '-t', 'probe:shown.0', 'allow-passthrough')
            scenario('visible-pane-inherits-on', 'shown', 'on', 812, True)
            pipe_capture = Path(directory) / 'piped-pane.raw'
            run('pipe-pane', '-O', '-t', 'probe:shown.0', f'cat >> {pipe_capture}')
            scenario('visible-pane-with-output-pipe', 'shown', 'on', 815, True)
            run('pipe-pane', '-t', 'probe:shown.0')
            scenario('hidden-pane-inherits-on', 'hidden', 'on', 813, False)
            run('set-option', '-p', '-t', 'probe:hidden.0', 'allow-passthrough', 'all')
            scenario('hidden-pane-override-all', 'hidden', 'all', 814, True)
            reader = Path(directory) / 'read-reply.py'
            reader.write_text(
                'import os, pathlib, select, sys, tty\n'
                'path = pathlib.Path(sys.argv[1])\n'
                'tty.setraw(0)\n'
                'path.with_suffix(".ready").touch()\n'
                'os.write(1, bytes.fromhex(sys.argv[2]))\n'
                'received = bytearray()\n'
                'while select.select([0], [], [], 1.2)[0]:\n'
                '    received.extend(os.read(0, 4096))\n'
                'path.write_bytes(received)\n'
            )
            # Kitty's terminal-assigned-ID flow: transmit using I=919, then
            # route the terminal's correlated response back through tmux.
            request = b'\x1b_Ga=t,I=919,s=1,v=1,f=24;AAAA\x1b\\'
            envelope = b'\x1bPtmux;' + request.replace(b'\x1b', b'\x1b\x1b') + b'\x1b\\'
            reply = b'\x1b_Gi=8390123,I=919;OK\x1b\\'
            target = 'probe:shown.0'
            second = run('split-window', '-hdP', '-F', '#{pane_id}', '-t', target, '/bin/sh')
            replies = []

            for trial, focus in [('requester-focused', target), ('neighbor-focused', second)]:
                run('select-pane', '-t', target)
                raw = bytearray()
                result_paths = [Path(directory) / f'{trial}-{index}.bin' for index in range(2)]
                for index, (pane, path) in enumerate(zip((second, target), result_paths)):
                    arguments = [sys.executable, str(reader), str(path), envelope.hex() if index else '']
                    run('send-keys', '-t', pane, '-l', shlex.join(arguments))
                    run('send-keys', '-t', pane, 'Enter')
                    deadline = time.monotonic() + 4
                    while not path.with_suffix('.ready').exists() and time.monotonic() < deadline:
                        raw.extend(read_available(master, 0.03))
                    assert path.with_suffix('.ready').exists(), pane
                deadline = time.monotonic() + 4
                while request not in raw and time.monotonic() < deadline:
                    raw.extend(read_available(master, 0.03))
                assert request in raw, trial
                run('select-pane', '-t', focus)
                os.write(master, reply)

                deadline = time.monotonic() + 4
                while not all(path.exists() for path in result_paths) and time.monotonic() < deadline:
                    read_available(master, 0.03)
                assert all(path.exists() for path in result_paths), trial
                neighbor, requester = [path.read_bytes() for path in result_paths]
                replies.append({'scenario': trial, 'requester_exact': requester == reply,
                                'neighbor_exact': neighbor == reply, 'requester_bytes': len(requester),
                                'neighbor_bytes': len(neighbor)})
            def emit_from_inactive_pane(marker):
                apc = f'\x1b_Ga=q,q=2,i={marker},s=1,v=1,f=24;AAAA\x1b\\'.encode()
                dcs = b'\x1bPtmux;' + apc.replace(b'\x1b', b'\x1b\x1b') + b'\x1b\\'
                literal = ''.join(f'\\{byte:03o}' for byte in dcs)
                ack = Path(directory) / f'inactive-{marker}.done'
                run('send-keys', '-t', target, '-l', f"printf '{literal}'; : > {ack.name}")
                run('send-keys', '-t', target, 'Enter')
                deadline = time.monotonic() + 3
                while not ack.exists() and time.monotonic() < deadline:
                    read_available(master, 0.03)
                assert ack.exists(), f'inactive pane did not run probe {marker}'
                return apc, read_available(master, 0.4)

            run('select-pane', '-t', second)
            inactive_on_apc, inactive_on_output = emit_from_inactive_pane(920)
            inactive = {'allow_passthrough_on_forwards': inactive_on_apc in inactive_on_output}
            run('set-option', '-p', '-t', target, 'allow-passthrough', 'all')
            inactive_all_apc, inactive_all_output = emit_from_inactive_pane(921)
            inactive['allow_passthrough_all_forwards'] = inactive_all_apc in inactive_all_output
            assert inactive == {'allow_passthrough_on_forwards': True, 'allow_passthrough_all_forwards': True}, inactive

            # Kitty IDs are process-randomized, so use a reserved probe ID here.
            # Test actual image upload and virtual placement controls, not only queries.
            shared_id = 8388608
            query = f'\x1b_Ga=q,q=2,i={shared_id},s=1,v=1,f=24;AAAA\x1b\\'.encode()
            delete = f'\x1b_Ga=d,d=I,i={shared_id},q=2\x1b\\'.encode()

            def emit_exact(pane, apc, label, synchronized=False, alternate_screen=False):
                dcs = b'\x1bPtmux;' + apc.replace(b'\x1b', b'\x1b\x1b') + b'\x1b\\'
                if synchronized:
                    dcs = b'\x1b[?2026h' + dcs + b'\x1b[?2026l'
                if alternate_screen:
                    dcs = b'\x1b[?1049h' + dcs + b'\x1b[?1049l'
                payload = Path(directory) / f'{label}.dcs'
                payload.write_bytes(dcs)
                ack = Path(directory) / f'{label}.done'
                run('send-keys', '-t', pane, '-l', f'cat {payload.name}; : > {ack.name}')
                run('send-keys', '-t', pane, 'Enter')
                deadline = time.monotonic() + 3
                output = bytearray()
                while not ack.exists() and time.monotonic() < deadline:
                    output.extend(read_available(master, 0.03))
                assert ack.exists(), label
                output.extend(read_available(master, 0.3))
                return apc in output

            pi_range_probe_forwarded = emit_exact(target, query, 'pi-range-query')
            upload = (f'\x1b_Ga=t,f=100,i={shared_id},q=2,m=0;'.encode() + b'A' * 4096 + b'\x1b\\')
            placement = f'\x1b_Ga=p,U=1,i={shared_id},c=24,r=12,q=2;\x1b\\'.encode()
            upload_forwarded = emit_exact(target, upload, 'image-upload-4k')
            placement_forwarded = emit_exact(target, placement, 'virtual-placement')
            synchronized_upload_forwarded = emit_exact(target, upload, 'synchronized-image-upload', True)
            alternate_screen_upload_forwarded = emit_exact(
                target, upload, 'alternate-screen-image-upload', alternate_screen=True,
            )
            foreign_delete_forwarded = emit_exact(second, delete, 'foreign-range-delete')
            hidden_foreign_delete_forwarded = emit_exact('probe:hidden.0', delete, 'hidden-foreign-range-delete')
            assert all((pi_range_probe_forwarded, upload_forwarded, placement_forwarded,
                        synchronized_upload_forwarded, foreign_delete_forwarded,
                        alternate_screen_upload_forwarded, hidden_foreign_delete_forwarded))
            collision = {
                'modeled_pi_pane': target,
                'shared_id': shared_id,
                'modeled_owner_command_forwarded': pi_range_probe_forwarded,
                '4k_image_upload_forwarded': upload_forwarded,
                'virtual_placement_forwarded': placement_forwarded,
                'synchronized_4k_image_upload_forwarded': synchronized_upload_forwarded,
                'alternate_screen_4k_image_upload_forwarded': alternate_screen_upload_forwarded,
                'neighbor_foreign_delete_forwarded': foreign_delete_forwarded,
                'hidden_all_foreign_delete_forwarded': hidden_foreign_delete_forwarded,
                'same_id_namespace_visible_to_outer_terminal': True,
                'scope_limit': 'A shell pane emits protocol-shaped commands using a fixed probe ID; the synthetic PTY proves tmux forwards upload data, virtual placement, query, and deletes to one outer terminal stream. It does not prove Ghostty raster rendering.'
            }
            report = {'tmux': version, 'terminal': 'synthetic PTY',
                      'scenarios': observed,
                      'terminal_assigned_id_request': request.decode('ascii', errors='replace'),
                      'terminal_assigned_id_reply': reply.decode('ascii', errors='replace'),
                      'kitty_replies': replies,
                      'visible_inactive_pane': inactive, 'cross_sender_id_collision': collision}
            evidence = Path(os.environ.get('PI_IMAGE_EVIDENCE', str(Path(__file__).parents[2] / 'docs' / 'evidence' / 'tmux-image-passthrough.json')))
            evidence.parent.mkdir(parents=True, exist_ok=True)
            evidence.write_text(json.dumps(report, indent=2) + '\n')
            print(json.dumps(report, indent=2))
        finally:
            run('kill-server', check=False)
            if client is not None:
                if client.poll() is None:
                    client.terminate()
                client.wait(timeout=5)
            if slave is not None:
                os.close(slave)
            os.close(master)


if __name__ == '__main__':
    main()
