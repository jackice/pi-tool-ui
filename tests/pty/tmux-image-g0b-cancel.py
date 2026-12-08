#!/usr/bin/env python3
"""G0-B B02：提交前/后取消探针。"""

import argparse
import base64
import errno
import fcntl
import importlib.util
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

from tmux_image_fixture import png_fixture

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('official_probe', HERE / 'tmux-image-official.py')
probe = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(probe)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pi-bin', default=shutil.which('pi'))
    parser.add_argument('--out', type=Path)
    parser.add_argument('--delay-ms', type=int, default=1200)
    args = parser.parse_args()
    pi = str(Path(args.pi_bin or shutil.which('pi')).absolute())
    provider = HERE / 'tmux-image-official-provider.ts'
    version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
    with tempfile.TemporaryDirectory(prefix='pi-g0b-cancel-') as directory:
        work = Path(directory)
        agent = work / 'agent'
        agent.mkdir()
        (agent / 'settings.json').write_text(json.dumps({'terminal': {'showImages': True}}))
        image = png_fixture(padding=7000)
        (work / 'fixture.png').write_bytes(image)
        base64_data = base64.b64encode(image).decode('ascii')
        log = work / 'events.jsonl'
        env = {
            'PATH': os.environ['PATH'], 'HOME': str(work), 'TERM': 'tmux-256color',
            'TMUX': str(work / 'unused.sock') + ',1,0',
            'PI_HYPERLINKS': '0', 'PI_TELEMETRY': '0',
            'PI_TMUX_IMAGE_PROBE_LOG': str(log),
            'PI_TMUX_IMAGE_PROBE_IMAGE': 'fixture.png',
            'PI_TMUX_IMAGE_PROBE_ID': '66051',
            'PI_IMAGE_DELAY_UPLOAD_MS': str(args.delay_ms),
        }
        command = [
            pi, '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp',
            '--no-skills', '--no-prompt-templates', '--no-context-files', '--no-session',
            '-e', str(provider), '--model', 'tmux-image-official/local',
            '--tools', 'read', '--tui-mode', 'regular', 'Read the local fixture',
        ]
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 0, 0))
        process = subprocess.Popen(command, env=env, cwd=work, stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        output = bytearray()
        try:
            probe.read_until(master, output, probe.DONE, timeout=30)
            probe.read_until(master, output, probe.SUMMARY, timeout=30)
            # 提交前取消：展开后立即折叠，延迟计时器尚未完成。
            start = len(output)
            os.write(master, b'\x0f')
            time.sleep(0.05)
            os.write(master, b'\x0f')
            probe.drain(master, output, args.delay_ms / 1000 + 0.8)
            early = probe.Capture(bytes(output[start:]), [], base64_data, 66051)
            assert not early.uploads(), early.summary()
            assert early.placeholder_count() == 0, early.summary()

            # 延迟完成后再展开：完整上传，然后折叠定向删除。
            expand_start = len(output)
            os.write(master, b'\x0f')
            probe.read_until(master, output, probe.PLACEHOLDER, timeout=20, start=expand_start)
            probe.drain(master, output, 1.0)
            expanded = probe.Capture(bytes(output[expand_start:]), [], base64_data, 66051)
            assert expanded.uploads() and expanded.actions('p'), expanded.summary()
            collapse_start = len(output)
            os.write(master, b'\x0f')
            probe.drain(master, output, 0.8)
            collapsed = probe.Capture(bytes(output[collapse_start:]), [], base64_data, 66051)
            assert len(collapsed.actions('d')) == 1, collapsed.summary()
            report = {
                'pi_version': version,
                'host': '官方包 PTY，模拟 tmux 能力分支',
                'delayMs': args.delay_ms,
                'cancel_before_commit': {'uploads': 0, 'placeholders': 0},
                'cancel_after_commit': {'uploads': len(expanded.uploads()), 'deletes': len(collapsed.actions('d'))},
            }
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
            print(json.dumps(report, ensure_ascii=False, indent=2))
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=3)
            os.close(master)


if __name__ == '__main__':
    main()
