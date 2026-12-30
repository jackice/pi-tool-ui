#!/usr/bin/env python3
"""SIGTERM 退出定向删除：真实 tmux outer APC 证据。"""

import json, os, pty, select, shlex, shutil, signal, struct, subprocess, tempfile, termios, threading, time, fcntl
from pathlib import Path
from tmux_image_fixture import png_fixture
ROOT = Path(__file__).resolve().parents[2]
SOCK = 'pi-p2-exit-fs'
PH = chr(0x10eeee).encode()

def tm(*a): return subprocess.run(['tmux', '-L', SOCK, *a], capture_output=True, text=True)
def main():
    pi = shutil.which('pi'); assert pi
    tm('kill-server')
    with tempfile.TemporaryDirectory(prefix='pi-p2-exit-') as d:
        w = Path(d); ag = w/'agent'; ag.mkdir()
        (ag/'settings.json').write_text(json.dumps({'terminal': {'showImages': True, 'images': 'auto'},
            'radiusIntroShown': True,
            'toolUi': {'enabled': True, 'tools': {'read': {'enabled': True, 'layout': 'legacy'}},
                       'images': {'enabled': True, 'maxWidthCells': 60, 'maxHeightCells': 20}}}))
        (w/'fixture.png').write_bytes(png_fixture(padding=7000))
        tm('new-session', '-d', '-s', 'main', 'bash', '--noprofile', '--norc'); time.sleep(.5)
        m, s = pty.openpty(); fcntl.ioctl(s, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 1700, 3344))
        c = subprocess.Popen(['tmux', '-L', SOCK, 'attach-session', '-t', 'main'], stdin=s, stdout=s, stderr=s,
                             env={**os.environ, 'TERM': 'xterm-256color'})
        os.close(s); buf = bytearray(); stop = threading.Event()
        def rd():
            while not stop.is_set():
                try: ready = select.select([m], [], [], .1)[0]
                except OSError: return
                if ready:
                    try: data = os.read(m, 65536)
                    except OSError: return
                    if not data: return
                    buf.extend(data)
        threading.Thread(target=rd, daemon=True).start()
        try:
            time.sleep(1)
            pane = tm('list-panes', '-t', 'main:', '-F', '#{pane_id}').stdout.splitlines()[0]
            cmd = 'cd ' + shlex.quote(str(w)) + ' && ' + shlex.join(['env', 'TERM_PROGRAM=ghostty', 'PI_HYPERLINKS=0',
                'PI_TELEMETRY=0', 'PI_A07_IMAGE=fixture.png', pi, '--agent-dir', str(ag), '--offline', '--no-extensions',
                '--no-mcp', '--no-skills', '--no-prompt-templates', '--no-context-files', '--no-session',
                '-e', str(ROOT/'dist/index.js'), '-e', str(ROOT/'tests/pty/a07-image-provider.ts'), '--model',
                'a07-image/local', '--tools', 'read', '--tui-mode', 'fullscreen', 'Read the local fixture'])
            tm('set-option', '-g', 'allow-passthrough', 'on'); tm('send-keys', '-t', pane, cmd, 'Enter')
            end = time.time() + 30
            while buf.find(b'A07_PI_DONE') < 0:
                if time.time() > end: raise AssertionError('no done')
                time.sleep(.2)
            tm('send-keys', '-t', pane, 'C-o'); end = time.time() + 20
            while buf.find(PH) < 0:
                if time.time() > end: raise AssertionError('no placeholder')
                time.sleep(.2)
            before = len(buf)
            shell_pid = int(tm('list-panes', '-t', 'main:', '-F', '#{pane_pid}').stdout.splitlines()[0])
            children = subprocess.check_output(['pgrep', '-P', str(shell_pid)], text=True).split();             assert children
            os.kill(int(children[0]), signal.SIGTERM)
            time.sleep(1.5)
            after = bytes(buf[before:])
            report = {
                'pi_version': subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip(),
                'tmux': tm('display-message', '-p', '#{client_termname}').stdout.strip(),
                'exit_apc': after.count(b'\x1b_G'), 'exit_deletes': after.count(b'\x1b_Ga=d'),
                'exit_uploads': after.count(b'\x1b_Ga=t'), 'exit_placements': after.count(b'\x1b_Ga=p'),
                'exit_placeholders': after.count(PH),
                'tmux_version': subprocess.run(['tmux', '-V'], capture_output=True, text=True, check=True).stdout.strip(),
                'mode': 'fullscreen',
                'scope': 'G3 (post-G2)',
                'deferred': [],
            }
            assert report['exit_deletes'] >= 1, report
            assert report['exit_uploads'] == 0 and report['exit_placements'] == 0, report
            (ROOT/'docs/evidence/g3-exit-sigterm-fullscreen.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
            print(json.dumps(report, ensure_ascii=False, indent=2))
        finally:
            stop.set()
            if c.poll() is None: c.kill(); c.wait(timeout=3)
            os.close(m); tm('kill-server')
if __name__ == '__main__': main()
