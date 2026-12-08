#!/usr/bin/env python3
"""G0-C：真实 Ghostty + tmux 双 pane 首显与折叠视觉探针。"""

import argparse
import base64
import json
import os
from pathlib import Path
import shlex
import shutil
import struct
import subprocess
import tempfile
import time
import zlib

from tmux_image_fixture import png_fixture


def complex_png(width=320, height=180):
    def chunk(kind, content):
        return struct.pack('>I', len(content)) + kind + content + struct.pack('>I', zlib.crc32(kind + content))
    bands = ((255, 0, 255), (0, 255, 255), (255, 128, 0), (255, 255, 255))
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        band = bands[y * len(bands) // height]
        for x in range(width):
            raw.extend(band)
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(bytes(raw), 1)) + chunk(b'IEND', b''))


def prepare_work(root, name, image, image_id, mode):
    work = root / name
    agent = work / 'agent'
    agent.mkdir(parents=True)
    (agent / 'settings.json').write_text(json.dumps({'terminal': {'showImages': True}}))
    (work / 'fixture.png').write_bytes(image)
    log = work / 'events.jsonl'
    script = work / 'run.sh'
    pi = str(Path(shutil.which('pi')).absolute())
    provider = Path(__file__).with_name('tmux-image-official-provider.ts').resolve()
    command = [
        pi, '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp',
        '--no-skills', '--no-prompt-templates', '--no-context-files', '--no-session',
        '-e', str(provider), '--model', 'tmux-image-official/local',
        '--tools', 'read', '--tui-mode', mode, 'Read the local fixture',
    ]
    env = {
        'HOME': str(work), 'TERM': 'tmux-256color', 'PATH': os.environ['PATH'],
        'PI_HYPERLINKS': '0', 'PI_TELEMETRY': '0',
        'PI_TMUX_IMAGE_PROBE_LOG': str(log),
        'PI_TMUX_IMAGE_PROBE_IMAGE': 'fixture.png',
        'PI_TMUX_IMAGE_PROBE_ID': str(image_id),
    }
    script.write_text('#!/bin/sh\ncd ' + shlex.quote(str(work)) + '\nexec env '
                      + ' '.join(f'{key}={shlex.quote(value)}' for key, value in env.items())
                      + ' ' + shlex.join(command) + '\n')
    script.chmod(0o755)
    return work, log, script


def run(*args):
    return subprocess.run(['tmux', *args], capture_output=True, text=True, timeout=10, check=True).stdout.strip()


def wait_log(path, predicate, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
            if predicate(events):
                return events
        time.sleep(0.05)
    raise AssertionError((path, 'log timeout'))


def ghostty_window_id():
    code = '''import CoreGraphics
let opts: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
if let list = CGWindowListCopyWindowInfo(opts, kCGNullWindowID) as? [[String: Any]] {
  for w in list {
    let owner = w[kCGWindowOwnerName as String] as? String ?? ""
    if owner == "Ghostty" { print(w[kCGWindowNumber as String] ?? ""); break }
  }
}'''
    output = subprocess.run(['swift', '-e', code], capture_output=True, text=True, timeout=60, check=True).stdout.strip()
    assert output, 'Ghostty window not found'
    return output.splitlines()[0]


def screenshot(path):
    subprocess.run(['screencapture', '-l', ghostty_window_id(), '-x', str(path)], check=True, timeout=30)


def magick(*args):
    return subprocess.run(['magick', *args], capture_output=True, text=True, timeout=30, check=True).stdout.strip()


def analyze(path):
    size = subprocess.run(['magick', str(path), '-format', '%w %h', 'info:'], capture_output=True, text=True, check=True).stdout.split()
    width, height = int(size[0]), int(size[1])
    raw = subprocess.run(['magick', str(path), '-resize', '50%', '-depth', '8', 'rgb:-'], capture_output=True, check=True).stdout
    sw, sh = width // 2, height // 2
    assert len(raw) == sw * sh * 3, (len(raw), sw, sh)
    targets = {'red': (255, 0, 0), 'green': (0, 255, 0), 'blue': (0, 0, 255), 'yellow': (255, 255, 0),
               'magenta': (255, 0, 255), 'cyan': (0, 255, 255)}
    stats = {name: {'count': 0, 'minx': sw, 'miny': sh, 'maxx': -1, 'maxy': -1} for name in targets}
    for index in range(sw * sh):
        r, g, b = raw[index * 3:index * 3 + 3]
        for name, (tr, tg, tb) in targets.items():
            if abs(r - tr) <= 45 and abs(g - tg) <= 45 and abs(b - tb) <= 45:
                item = stats[name]
                item['count'] += 1
                x, y = index % sw, index // sw
                item['minx'] = min(item['minx'], x)
                item['miny'] = min(item['miny'], y)
                item['maxx'] = max(item['maxx'], x)
                item['maxy'] = max(item['maxy'], y)
                break
    result = {}
    for name, item in stats.items():
        if item['count'] == 0:
            result[name] = {'fraction': 0.0, 'center': None}
        else:
            result[name] = {
                'fraction': item['count'] / (sw * sh),
                'center': ((item['minx'] + item['maxx']) / 2, (item['miny'] + item['maxy']) / 2),
            }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('regular', 'fullscreen'), default='regular')
    parser.add_argument('--rounds', type=int, default=10)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if not os.environ.get('TMUX'):
        raise SystemExit('run inside tmux')
    session = run('display-message', '-p', '-t', os.environ['TMUX_PANE'], '#{session_name}')
    active = [line.split()[0] for line in run('list-windows', '-t', session, '-F', '#{window_id} #{window_active}').splitlines() if line.endswith(' 1')]
    previous_window = active[0] if active else run('display-message', '-p', '-t', session, '#{window_id}')
    window = 'pi-g0c'
    window_id = None
    pane_ids = []
    try:
        run('run-shell', '-b', f'tmux new-window -d -t {shlex.quote(session + ":")} -n {window} /bin/sh')
        deadline = time.monotonic() + 10
        while not pane_ids and time.monotonic() < deadline:
            try:
                pane_ids = run('list-panes', '-t', f'{session}:{window}', '-F', '#{pane_id}').splitlines()
            except subprocess.CalledProcessError:
                time.sleep(0.1)
        assert pane_ids, 'temp window not created'
        window_id = next((line.split()[0] for line in run('list-windows', '-t', session, '-F', '#{window_id} #{window_name}').splitlines() if line.endswith(' ' + window)), None)
        assert window_id is not None, 'temp window id missing'
        left = pane_ids[0]
        right = run('split-window', '-hdP', '-F', '#{pane_id}', '-t', left, '-c', os.getcwd(), '/bin/sh')
        run('select-window', '-t', window_id)
        assert run('display-message', '-p', '-t', window_id, '#{window_active}') == '1', 'temp window not active'
        run('select-pane', '-t', left)
        time.sleep(0.5)

        with tempfile.TemporaryDirectory(prefix='pi-g0c-') as directory:
            root = Path(directory)
            left_work, left_log, left_script = prepare_work(root, 'left', png_fixture(), 66051, args.mode)
            right_work, right_log, right_script = prepare_work(root, 'right', complex_png(), 66052, args.mode)
            run('send-keys', '-t', left, '-l', f'sh {shlex.quote(str(left_script))}')
            run('send-keys', '-t', left, 'Enter')
            run('send-keys', '-t', right, '-l', f'sh {shlex.quote(str(right_script))}')
            run('send-keys', '-t', right, 'Enter')
            wait_log(left_log, lambda items: any(item.get('event') == 'render_result' for item in items))
            wait_log(right_log, lambda items: any(item.get('event') == 'render_result' for item in items))
            time.sleep(1.0)

            out = args.out or Path('docs/evidence/g0c')
            out.mkdir(parents=True, exist_ok=True)
            rounds = []
            for pane in (left, right):
                run('send-keys', '-t', pane, 'C-o')
            time.sleep(2.0)
            for round_index in range(args.rounds):
                if round_index > 0:
                    for pane in (left, right):
                        run('send-keys', '-t', pane, 'C-o')
                    time.sleep(0.8)
                    for pane in (left, right):
                        run('send-keys', '-t', pane, 'C-o')
                    time.sleep(2.0)
                shot = out / f'{args.mode}-round-{round_index:02d}.png'
                screenshot(shot)
                metrics = analyze(shot)
                rounds.append({'round': round_index, 'screenshot': str(shot), 'metrics': metrics})
                assert metrics['red']['fraction'] > 0.0005 and metrics['green']['fraction'] > 0.0005, metrics
                assert metrics['blue']['fraction'] > 0.0005 and metrics['yellow']['fraction'] > 0.0005, metrics
                assert metrics['magenta']['fraction'] > 0.0005 and metrics['cyan']['fraction'] > 0.0005, metrics
                if round_index == 0:
                    red, green, blue = metrics['red']['center'], metrics['green']['center'], metrics['blue']['center']
                    assert red and green and blue and red[0] < green[0] and red[1] < blue[1], metrics

            # left collapse: right image must remain
            run('send-keys', '-t', left, 'C-o')
            time.sleep(2.0)
            collapsed = out / f'{args.mode}-left-collapsed.png'
            screenshot(collapsed)
            collapsed_metrics = analyze(collapsed)
            assert collapsed_metrics['magenta']['fraction'] > 0.0005 and collapsed_metrics['cyan']['fraction'] > 0.0005, collapsed_metrics
            assert collapsed_metrics['red']['fraction'] < rounds[0]['metrics']['red']['fraction'] * 0.5, collapsed_metrics
            # re-expand left
            run('send-keys', '-t', left, 'C-o')
            time.sleep(2.0)
            reopened = out / f'{args.mode}-left-reopened.png'
            screenshot(reopened)
            reopened_metrics = analyze(reopened)
            assert reopened_metrics['red']['fraction'] > 0.0005, reopened_metrics

            report = {
                'pi_version': subprocess.run([shutil.which('pi'), '--version'], capture_output=True, text=True, check=True).stdout.strip(),
                'tmux_version': subprocess.run(['tmux', '-V'], capture_output=True, text=True, check=True).stdout.strip(),
                'host': '真实 Ghostty + tmux 3.8 可见窗口，双 pane',
                'mode': args.mode,
                'rounds': rounds,
                'leftCollapsed': collapsed_metrics,
                'leftReopened': reopened_metrics,
                'screenshotDir': str(out),
            }
            if args.out:
                (out / f'report-{args.mode}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
            print(json.dumps({'mode': args.mode, 'rounds': len(rounds), 'first': rounds[0]['metrics'], 'collapsed': collapsed_metrics, 'reopened': reopened_metrics}, ensure_ascii=False, indent=2))
    finally:
        subprocess.run(['tmux', 'select-window', '-t', previous_window], capture_output=True, text=True, timeout=10)
        target = window_id or f'{session}:{window}'
        subprocess.run(['tmux', 'kill-window', '-t', target], capture_output=True, text=True, timeout=10)


if __name__ == '__main__':
    main()
