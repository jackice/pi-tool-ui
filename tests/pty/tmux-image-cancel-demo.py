#!/usr/bin/env python3
"""Verify the automatic cancel demo through real tmux and a synthetic outer PTY."""
import fcntl
import json
import os
import pty
import re
import select
import struct
import subprocess
import termios
import time
from pathlib import Path


def wait_for(master, output, needle, timeout=35):
    deadline = time.monotonic() + timeout
    while needle not in output and time.monotonic() < deadline:
        if select.select([master], [], [], 0.1)[0]:
            try:
                output.extend(os.read(master, 65536))
            except OSError:
                break
    assert needle in output, f'missing {needle!r}; tail={output[-1000:]!r}'


def run():
    repo = Path(__file__).resolve().parents[2]
    prototype = repo.parent / 'pi-tmux-host-prototype'
    assert (prototype / 'packages/tui/src/tmux-image-frame.ts').exists(), prototype
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 0, 0))
    env = {**os.environ, 'TERM': 'xterm-256color'}
    output = bytearray()
    process = subprocess.Popen(
        ['python3', str(repo / 'tests/pty/tmux-image-prototype.py'), '--prototype', str(prototype), '--demo', 'cancel'],
        cwd=repo, env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
    )
    os.close(slave)
    try:
        wait_for(master, output, b'CANCEL DEMO COMPLETE')
        wait_for(master, output, b'TMUX_IMAGE_PROBE_NEXT_DONE')
        uploads = re.findall(rb'a=t,f=100,i=(\d+),q=2,m=\d;', output)
        deletes = re.findall(rb'a=d,d=I,i=(\d+),q=2;', output)
        placements = re.findall(rb'a=p,U=1,i=(\d+),', output)
        assert len(uploads) >= 3, uploads
        assert deletes, output[-1000:]
        cancelled_id = deletes[0]
        later_ids = [image_id for image_id in uploads if image_id != cancelled_id]
        assert later_ids, (uploads, deletes)
        later_id = later_ids[-1]
        assert later_id in placements, (uploads, placements)
        assert process.poll() is None, 'demo should remain attached so the Ghostty image can be inspected'
        return {
            'host': 'Pi automatic cancel demo through real tmux 3.8 + synthetic outer PTY',
            'automatic_cancel_and_second_read': True,
            'cancelled_image_id': int(cancelled_id),
            'later_image_id': int(later_id),
            'later_image_placed': True,
            'second_read_completed': True,
            'transmit_commands': len(uploads),
            'delete_commands': len(deletes),
            'placement_commands': len(placements),
            'ghostty_visual_confirmation': False,
            'limitation': 'PTY/tmux transport only; Ghostty image decoding/display still needs visual confirmation.'
        }
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
        os.close(master)


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
