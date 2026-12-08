#!/usr/bin/env python3
"""G0-B B03 补充：禁用、强制重绘、reload 替换、payload 基线。"""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import select
import shutil
import signal
import struct
import subprocess
import tempfile
import termios
import time

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('b03', HERE / 'tmux-image-g0b-b03.py')
b03 = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(b03)
probe = b03.probe


def run_case(pi, provider, root, name, show_images, resize=False, reload_after=False):
    work = root / name
    work.mkdir()
    process, master, output, log, base64_data = b03.spawn(pi, provider, work, show_images)
    try:
        probe.read_until(master, output, b'TMUX_IMAGE_OFFICIAL_DONE', timeout=30)
        b03.wait_log(log, lambda items: sum(1 for item in items if item.get('event') in ('render_result', 'order_render')) >= 2, master=master, output=output)
        start = len(output)
        os.write(master, b'\x0f')
        if show_images:
            probe.read_until(master, output, probe.PLACEHOLDER, timeout=20, start=start)
        probe.drain(master, output, 1.0)
        expanded = probe.Capture(bytes(output[start:]), [], base64_data, 66051)
        if resize:
            resize_start = len(output)
            fcntl_ioctl = __import__('fcntl').ioctl
            fcntl_ioctl(master, termios.TIOCSWINSZ, struct.pack('HHHH', 70, 90, 0, 0))
            process.send_signal(signal.SIGWINCH)
            probe.drain(master, output, 1.0)
            resized = probe.Capture(bytes(output[resize_start:]), [], base64_data, 66051)
        else:
            resized = None
        if reload_after:
            reload_start = len(output)
            os.write(master, b'/reload\r')
            probe.read_until(master, output, b'Reloaded keybindings, extensions', timeout=25, start=reload_start)
            probe.drain(master, output, 1.0)
            reloaded = probe.Capture(bytes(output[reload_start:]), [], base64_data, 66051)
        else:
            reloaded = None
        events = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
        return {
            'showImages': show_images,
            'expanded': expanded.summary(),
            'resize': resized.summary() if resized is not None else None,
            'reload': reloaded.summary() if reloaded is not None else None,
            'results': [item for item in events if item.get('event') in ('render_result', 'order_render')],
            'readCalls': sum(1 for item in events if item.get('event') == 'tool_call' and item.get('toolName') == 'read'),
        }
    finally:
        b03.stop(process, master, output)
        os.close(master)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pi-bin', default=shutil.which('pi'))
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    pi = str(Path(args.pi_bin or shutil.which('pi')).absolute())
    provider = HERE / 'tmux-image-official-provider.ts'
    version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
    with tempfile.TemporaryDirectory(prefix='pi-g0b-b03b-') as directory:
        root = Path(directory)
        disabled = run_case(pi, provider, root, 'disabled', False)
        assert disabled['expanded']['uploads'] == 0
        assert disabled['expanded']['placeholder_cells'] == 0
        forced = run_case(pi, provider, root, 'resize', True, resize=True)
        assert forced['resize']['uploads'] == 0
        reloaded = run_case(pi, provider, root, 'reload', True, reload_after=True)
        assert reloaded['reload']['deletes'] >= 1 and reloaded['reload']['uploads'] >= 1
        normal = run_case(pi, provider, root, 'payload', True)
        normal_payload = normal['results']
        disabled_payload = disabled['results']
        assert normal_payload and disabled_payload
        normal_signature = [(item.get('kinds'), item.get('imageHashes')) for item in normal_payload if not item.get('expanded')]
        disabled_signature = [(item.get('kinds'), item.get('imageHashes')) for item in disabled_payload if not item.get('expanded')]
        assert normal_signature == disabled_signature, (normal_signature, disabled_signature)
        report = {
            'pi_version': version,
            'host': '官方包 PTY，模拟 tmux 能力分支',
            'disabled': {'uploads': 0, 'placeholders': 0},
            'forceRedraw': {'uploads': forced['resize']['uploads'], 'placements': forced['resize']['placements']},
            'reloadReplace': {'deletes': reloaded['reload']['deletes'], 'uploads': reloaded['reload']['uploads'], 'readCalls': reloaded['readCalls']},
            'payloadBaseline': {'equal': True, 'signature': normal_signature},
        }
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
