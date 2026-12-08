#!/usr/bin/env python3
"""在当前真实 tmux client 下验证官方 Pi 图片探针的几何与隐藏门禁。

只创建一个隐藏窗口，不切换用户当前窗口，不修改 tmux 配置；结束后删除该窗口。
"""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('official_tmux', HERE / 'tmux-image-official-tmux.py')
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)


def wait_log(path, predicate, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
            if predicate(events):
                return events
        time.sleep(0.05)
    raise AssertionError((path, 'log condition timeout'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pi-bin', default=shutil.which('pi'))
    parser.add_argument('--out', type=Path)
    parser.add_argument('--force-visible', action='store_true')
    parser.add_argument('--visible', action='store_true')
    args = parser.parse_args()
    if not args.pi_bin:
        parser.error('pi was not found; pass --pi-bin')
    if not os.environ.get('TMUX'):
        raise SystemExit('must run inside tmux')
    tmux = shutil.which('tmux')
    assert tmux, 'tmux is required'
    pi = str(Path(args.pi_bin).absolute())
    provider = HERE / 'tmux-image-official-provider.ts'
    version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
    tmux_version = subprocess.run([tmux, '-V'], capture_output=True, text=True, check=True).stdout.strip()

    def run(*arguments):
        return subprocess.run([tmux, *arguments], capture_output=True, text=True, timeout=30, check=True).stdout.strip()

    clients = run('list-clients', '-F', '#{session_name}').splitlines()
    session = clients[0] if clients else run('display-message', '-p', '#{session_name}')
    window = f'pi-image-probe-{os.getpid()}'
    pane: str | None = None
    active_windows = [line.split()[0] for line in run('list-windows', '-t', session, '-F', '#{window_id} #{window_active}').splitlines() if line.endswith(' 1')]
    previous_window = active_windows[0] if active_windows else run('display-message', '-p', '-t', session, '#{window_id}')
    try:
        with tempfile.TemporaryDirectory(prefix='pi-image-real-client-') as directory:
            extra_env = {'PI_TMUX_IMAGE_FORCE_VISIBLE': '1'} if args.force_visible else None
            work, log, script = module.build_work(Path(directory), 'work', pi, provider, extra_env)
            detached = '' if args.visible else '-d '
            select = f'; tmux select-window -t {shlex.quote(session + ":" + window)}' if args.visible else ''
            run('run-shell', '-b', f'tmux new-window {detached}-t {shlex.quote(session + ":")} -n {shlex.quote(window)} /bin/sh{select}')
            pane = None
            deadline = time.monotonic() + 8
            while pane is None and time.monotonic() < deadline:
                try:
                    pane = run('list-panes', '-t', f'{session}:{window}', '-F', '#{pane_id}')
                except subprocess.CalledProcessError:
                    time.sleep(0.1)
            assert pane is not None, 'hidden window was not created'
            run('send-keys', '-t', pane, '-l', f'sh {script}')
            run('send-keys', '-t', pane, 'Enter')
            collapsed = wait_log(log, lambda events: any(item.get('event') == 'render_result' for item in events))
            geometry = run('display-message', '-p', '-t', pane,
                           '#{client_cell_width}\t#{client_cell_height}\t#{client_flags}\t#{window_active}\t#{session_attached}')
            width_text, height_text, flags, active, attached = geometry.split('\t')
            cell_width, cell_height = int(width_text), int(height_text)
            assert cell_width > 0 and cell_height > 0, geometry
            assert active == ('1' if args.visible else '0'), geometry
            assert attached == '1', geometry
            collapsed_result = next(item for item in reversed(collapsed) if item.get('event') == 'render_result')
            assert collapsed_result['tmuxGeometry']['cellWidthPx'] == cell_width, (collapsed_result, geometry)
            assert collapsed_result['tmuxGeometry']['cellHeightPx'] == cell_height, (collapsed_result, geometry)
            if args.visible:
                assert collapsed_result['visible'] is True, collapsed_result
            elif not args.force_visible:
                assert collapsed_result['visible'] is False, collapsed_result

            run('send-keys', '-t', pane, 'C-o')
            expanded = wait_log(log, lambda events: any(item.get('event') == 'render_result' and item.get('expanded') for item in events))
            expanded_result = next(item for item in reversed(expanded) if item.get('event') == 'render_result' and item.get('expanded'))
            grid = None
            if args.visible or args.force_visible:
                assert expanded_result['visible'] is True, expanded_result
                grid = next(item for item in expanded if item.get('event') == 'image_grid')
                assert grid['cellSize'] == {'widthPx': cell_width, 'heightPx': cell_height}, (grid, geometry)
            else:
                assert expanded_result['visible'] is False, expanded_result
                assert not any(item.get('event') == 'image_grid' for item in expanded), expanded

            result = {
                'pi_version': version,
                'tmux_version': tmux_version,
                'host': '当前真实 tmux client，可见临时窗口并恢复' if args.visible else '当前真实 tmux client，隐藏窗口，无窗口切换',
                'session': session,
                'geometry': {
                    'cellWidthPx': cell_width,
                    'cellHeightPx': cell_height,
                    'clientFlags': flags,
                    'windowActive': active == '1',
                    'sessionAttached': int(attached),
                },
                'provider': {
                    'collapsed': collapsed_result,
                    'expanded': expanded_result,
                    'imageGridEvents': 1 if (args.visible or args.force_visible) else 0,
                    'forcedVisible': args.force_visible,
                    'visible': args.visible,
                    'grid': grid,
                },
            }
            if args.out:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
            print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        if args.visible:
            subprocess.run([tmux, 'select-window', '-t', previous_window], capture_output=True, text=True, timeout=10)
        if pane is not None:
            subprocess.run([tmux, 'kill-window', '-t', pane], capture_output=True, text=True, timeout=10)
        subprocess.run([tmux, 'kill-window', '-t', f'{session}:{window}'], capture_output=True, text=True, timeout=10)


if __name__ == '__main__':
    main()
