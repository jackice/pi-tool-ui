"""Verify the isolated Pi host prototype using the repository's offline read provider."""

import argparse
import base64
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import shlex
import shutil
import struct
import subprocess
import threading
import tempfile
import termios
import tty
import time

from tmux_image_fixture import png_fixture


DONE = b'TMUX_IMAGE_PROBE_DONE'
CELL = chr(0x10eeee).encode()
SYNC_END = b'\x1b[?2026l'
APC = re.compile(rb'\x1b_G([^;]+);[^\x1b]*\x1b\\')
DCS = re.compile(rb'\x1bPtmux;\x1b\x1b_G([^;]+);[^\x1b]*\x1b\x1b\\\x1b\\')
OUTER_APC = re.compile(rb'\x1b_G([^;]+);[^\x1b]*\x1b\\')
DEMO_ENV_NAMES = (
    'HOME', 'PATH', 'TERM_PROGRAM', 'LC_ALL', 'PI_TMUX_IMAGE_PROTOTYPE',
    'PI_TMUX_IMAGE_PROBE_LOG', 'PI_TMUX_IMAGE_ORDER_PROBE',
    'PI_TMUX_IMAGE_PROBE_CHUNK_DELAY_MS', 'PI_TMUX_IMAGE_SWITCH_TARGET',
    'PI_TMUX_IMAGE_TREE', 'PI_HYPERLINKS', 'PI_TELEMETRY',
)


def with_demo_environment(env, command):
    return ['env', *(f'{name}={env[name]}' for name in DEMO_ENV_NAMES if env.get(name)), *command]


def read_frame(master, output, needle, start=0):
    deadline = time.monotonic() + 8
    while output.find(needle, start) < 0:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
            raise AssertionError((needle, output[-2000:].decode(errors='replace')))
        output.extend(os.read(master, 65536))
    return output.index(needle, start)


def controls(output, start=0):
    return [(part.start(), dict(item.split(b'=', 1) for item in part[1].split(b','))) for part in DCS.finditer(output, start)]


def summarize_split_pane(path):
    data = path.read_bytes() if path.exists() else b''
    commands = [match[1].split(b',') for match in DCS.finditer(data)]
    actions = [next((item[2:] for item in command if item.startswith(b'a=')), b'') for command in commands]
    image_ids = sorted({
        next((item[2:] for item in command if item.startswith(b'i=')), b'').decode()
        for command in commands
        if any(item.startswith(b'i=') for item in command)
    })
    virtual_placements = [
        dict(item.split(b'=', 1) for item in command if b'=' in item)
        for command, action in zip(commands, actions)
        if action == b'p' and b'U=1' in command
    ]
    return {
        'raw_bytes': len(data),
        'wrapped_apc_prefixes': data.count(b'\x1bPtmux;\x1b\x1b_G'),
        'bare_apc_prefixes': data.count(b'\x1b_G'),
        'wrapped_apc_commands': len(commands),
        'uploads': actions.count(b't'),
        'placements': actions.count(b'p'),
        'virtual_placements_default_id': sum(not place.get(b'p') for place in virtual_placements),
        'deletes': actions.count(b'd'),
        'placeholder_cells': data.count(CELL),
        'placeholder_foreground_colors': data.count(b'\x1b[38;2;'),
        'placeholder_color_resets': data.count(b'\x1b[39m'),
        'image_ids': image_ids,
    }


def summarize_outer_terminal(path):
    data = path.read_bytes() if path.exists() else b''
    controls = [dict(item.split(b'=', 1) for item in match.group(1).split(b',') if b'=' in item)
                for match in OUTER_APC.finditer(data)]
    actions = [control.get(b'a', b'') for control in controls]
    return {
        'raw_bytes': len(data),
        'bare_apc_commands': len(controls),
        'uploads': actions.count(b't'),
        'placements': actions.count(b'p'),
        'deletes': actions.count(b'd'),
        'virtual_placements_default_id': sum(
            control.get(b'a') == b'p' and control.get(b'U') == b'1' and not control.get(b'p')
            for control in controls
        ),
        'image_ids': sorted({control[b'i'].decode() for control in controls if control.get(b'i')}),
        'placeholder_cells': data.count(CELL),
    }


def summarize_split_log(path):
    events = []
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    results = [event for event in events if event.get('event') == 'result']
    expanded_results = [event for event in results if event.get('expanded') is True]
    host_events = [event for event in events if event.get('event') == 'tmux_image_host']
    preview_gates = [event for event in events if event.get('event') == 'tmux_image_preview_gate']
    return {
        'events': len(events),
        'read_calls': sum(event.get('event') == 'read' for event in events),
        'image_results': sum('image' in event.get('kinds', []) for event in results),
        'expanded_image_results': sum(
            event.get('expanded') is True and 'image' in event.get('kinds', []) for event in results
        ),
        'latest_render': ({
            'expanded': results[-1].get('expanded'),
            'show_images': results[-1].get('showImages'),
            'kinds': results[-1].get('kinds'),
        } if results else None),
        'expanded_render_seen': bool(expanded_results),
        'latest_preview_gate': preview_gates[-1] if preview_gates else None,
        'capability_results': [
            {
                'pane': event.get('pane'),
                'term': event.get('terminal'),
                'term_program': event.get('termProgram'),
                'result': event.get('capability'),
            }
            for event in host_events if event.get('stage') == 'capability-result'
        ],
        'preview_requests': [
            {key: event.get(key) for key in ('pane', 'accepted', 'blocked', 'frameReady', 'previewCreated')}
            for event in host_events if event.get('stage') == 'preview-request'
        ],
    }


def prepare(prototype, mode, root, terminal_settings, enabled):
    agent = root / 'agent'
    agent.mkdir(parents=True)
    mock_bin = root / 'mock-bin'
    mock_bin.mkdir()
    tmux_mock = mock_bin / 'tmux'
    tmux_mock.write_text('''#!/bin/sh
[ -z "$PI_TMUX_MOCK_LOG" ] || printf '%s\\n' "$*" >> "$PI_TMUX_MOCK_LOG"
case "$*" in
  *show-options*) printf 'on\\n' ;;
  *display-message*) printf '%%0\\t@0\\t80\\t24\\n' ;;
  *list-clients*) printf '/dev/pts/1\\txterm-ghostty\\t@0\\n' ;;
  *) exit 1 ;;
esac
''')
    tmux_mock.chmod(0o755)
    (root / 'fixture.png').write_bytes(png_fixture())
    (root / 'fixture-next.png').write_bytes(png_fixture(reverse=True))
    (agent / 'settings.json').write_text(json.dumps({'terminal': terminal_settings}))
    log = root / 'read.jsonl'
    provider = Path(__file__).with_name('tmux-image-provider.ts').resolve()
    command = [
        shutil.which('node'), '--import', str(prototype / 'packages/coding-agent/src/experimental/source-resolver.ts'),
        str(prototype / 'packages/coding-agent/src/cli.ts'),
        '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp', '--no-session',
        '--no-skills', '--no-prompt-templates', '--no-context-files',
        '-e', str(provider), '--model', 'tool-ui-image-probe/local',
        '--tools', 'read,image-order-probe', '--tui-mode', mode,
        'Run image order probe' if os.environ.get('PI_TMUX_IMAGE_ORDER_PROBE') == '1' else 'Read the local PNG',
    ]
    env = {
        'PATH': str(mock_bin) + os.pathsep + os.environ['PATH'], 'HOME': str(root), 'TERM': 'tmux-256color',
        'TMUX': str(root / 'synthetic.sock') + ',1,0', 'TMUX_PANE': '%0', 'PI_HYPERLINKS': '0', 'PI_TELEMETRY': '0',
        'PI_TMUX_IMAGE_PROTOTYPE': '1' if enabled else '0',
        'PI_TMUX_MOCK_LOG': str(root / 'tmux-mock.log'),
        'PI_TMUX_IMAGE_PROBE_LOG': str(log),
        'PI_TMUX_IMAGE_ORDER_PROBE': os.environ.get('PI_TMUX_IMAGE_ORDER_PROBE', '0'),
    }
    return command, env, log


def run_image_order(prototype, mode, root, enabled=True):
    previous = os.environ.get('PI_TMUX_IMAGE_ORDER_PROBE')
    os.environ['PI_TMUX_IMAGE_ORDER_PROBE'] = '1'
    try:
        command, env, log = prepare(prototype, mode, root, {}, enabled)
    finally:
        if previous is None:
            os.environ.pop('PI_TMUX_IMAGE_ORDER_PROBE', None)
        else:
            os.environ['PI_TMUX_IMAGE_ORDER_PROBE'] = previous
    (root / 'fixture-next.png').write_bytes(png_fixture(reverse=True, width=320, height=180))
    fixture_dimensions = [
        list(struct.unpack('>II', (root / name).read_bytes()[16:24]))
        for name in ('fixture.png', 'fixture-next.png')
    ]
    assert fixture_dimensions == [[16, 16], [320, 180]], fixture_dimensions

    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 0, 0))
    output = bytearray()
    process = None
    try:
        process = subprocess.Popen(command, env=env, cwd=root, stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        slave = None
        done = b'TMUX_IMAGE_ORDER_PROBE_DONE'
        done_at = read_frame(master, output, done)
        read_frame(master, output, SYNC_END, done_at)
        assert not controls(output) and CELL not in output

        start = len(output)
        os.write(master, b'\x0f')
        before = read_frame(master, output, b'ORDER_TEXT_BEFORE', start)
        if enabled:
            first_image = read_frame(master, output, CELL, before)
            middle = read_frame(master, output, b'ORDER_TEXT_MIDDLE', first_image)
            second_image = read_frame(master, output, CELL, middle)
            after = read_frame(master, output, b'ORDER_TEXT_AFTER', second_image)
        else:
            middle = read_frame(master, output, b'ORDER_TEXT_MIDDLE', before)
            after = read_frame(master, output, b'ORDER_TEXT_AFTER', middle)
        read_frame(master, output, SYNC_END, after)
        if enabled:
            # Force one full-screen repaint after the asynchronous capability probe.
            # Differential updates may contain image rows but omit unchanged text rows.
            repaint_start = len(output)
            fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 99, 0, 0))
            os.kill(process.pid, signal.SIGWINCH)
            read_frame(master, output, SYNC_END, repaint_start)

        frame = output[start:]
        final_frame_start = frame.rfind(b'\x1b[?2026h')
        assert final_frame_start >= 0, 'final synchronized frame was not found'
        final_frame_end = frame.find(SYNC_END, final_frame_start)
        assert final_frame_end >= 0, 'final synchronized frame did not complete'
        screen = frame[final_frame_start:final_frame_end]
        before_at = screen.find(b'ORDER_TEXT_BEFORE')
        middle_at = screen.find(b'ORDER_TEXT_MIDDLE')
        after_at = screen.find(b'ORDER_TEXT_AFTER')
        assert 0 <= before_at < middle_at < after_at
        commands = controls(frame)
        ids = []
        if enabled:
            first_cell = screen.find(CELL)
            second_cell = screen.find(CELL, middle_at)
            assert 0 <= before_at < first_cell < middle_at < second_cell < after_at, {
                'marker_offsets': [before_at, first_cell, middle_at, second_cell, after_at],
                'marker_context': [
                    screen[max(0, offset - 160):offset + 120].decode(errors='replace')
                    for offset in [before_at, first_cell, middle_at, second_cell, after_at]
                ],
            }
            uploads = [(position, fields) for position, fields in commands if fields[b'a'] == b't']
            placements = [(position, fields) for position, fields in commands if fields[b'a'] == b'p']
            assert len(uploads) == 2 and len(placements) == 2, commands
            ids = [fields[b'i'] for _, fields in placements]
            assert len(set(ids)) == 2 and [fields[b'i'] for _, fields in uploads] == ids, commands
        else:
            assert not commands and CELL not in screen, commands
            assert screen.count(b'IMAGE_PREVIEW_UNAVAILABLE') == 2
        events = [json.loads(line) for line in log.read_text().splitlines()]
        result = next(row for row in events if row['event'] == 'image_order_result')
        model_payload = next(row for row in events if row['event'] == 'model_payload_after_tool')
        mixed_sequences = model_payload['contentSequences']
        expected_payload_sequence = [
            {'type': 'text', 'text': 'ORDER_TEXT_BEFORE'},
            {'type': 'image', 'mimeType': result['mimeTypes'][0], 'imageHash': result['imageHashes'][0]},
            {'type': 'text', 'text': 'ORDER_TEXT_MIDDLE'},
            {'type': 'image', 'mimeType': result['mimeTypes'][1], 'imageHash': result['imageHashes'][1]},
            {'type': 'text', 'text': 'ORDER_TEXT_AFTER'},
        ]
        assert result['mimeTypes'] == ['image/png', 'image/png'], result
        assert expected_payload_sequence in mixed_sequences, (provider_requests, expected_payload_sequence)
        return {
            'mode': mode,
            'host_enabled': enabled,
            'block_kinds': result['kinds'],
            'text_order': result['text'],
            'image_hashes': result['imageHashes'],
            'fixture_dimensions': fixture_dimensions,
            'distinct_image_ids': [int(value) for value in ids],
            'uploads': len(ids),
            'placements': len(ids),
            'screen_order': ['text-before', 'image-1', 'text-middle', 'image-2', 'text-after'] if enabled else ['text-before', 'image-1 omitted', 'text-middle', 'image-2 omitted', 'text-after'],
            'model_payload_result_sequence': expected_payload_sequence,
            'model_payload_content_sequences': mixed_sequences,
        }
    finally:
        if process is not None:
            if process.poll() is None:
                os.write(master, b'\x03')
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
        if slave is not None:
            os.close(slave)
        os.close(master)


def run(prototype, mode, root, terminal_settings, enabled=True, overlay_probe=False, lifecycle=False, redraw_count=6, terminal_resize=False):
    command, env, log = prepare(prototype, mode, root, terminal_settings, enabled)
    result = run_pty(command, env, log, root, terminal_settings, enabled, overlay_probe, lifecycle, redraw_count=redraw_count, terminal_resize=terminal_resize)
    mock_log = root / 'tmux-mock.log'
    calls = mock_log.read_text().splitlines() if mock_log.exists() else []
    result['tmux_calls'] = len(calls)
    result['tmux_capability_calls'] = sum(
        any(tuple(parts[index:index + len(command)]) == command for index in range(len(parts) - len(command) + 1))
        for parts in (call.split() for call in calls)
        for command in (('show-options', '-Apqv'), ('display-message', '-pt'), ('list-clients', '-F'))
    )
    result['tmux_capability_probe_batches'] = result['tmux_capability_calls'] // 3
    return result


def run_pty(command, env, log, root, terminal_settings, enabled=True, overlay_probe=False, lifecycle=False, replay=False, switch_session=False, redraw_count=6, terminal_resize=False):
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 100, 0, 0))
    output = bytearray()
    process = None
    try:
        process = subprocess.Popen(command, env=env, cwd=root, stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        slave = None
        read_frame(master, output, SYNC_END, read_frame(master, output, DONE))
        assert not controls(output) and CELL not in output

        expanded = len(output)
        os.write(master, b'\x0f')
        expect_image = enabled and terminal_settings.get('showImages', True) and terminal_settings.get('images', 'auto') == 'auto'
        if expect_image:
            cell = read_frame(master, output, CELL, expanded)
            read_frame(master, output, SYNC_END, cell)
            first = controls(output)
            assert [fields[b'a'] for _, fields in first] == [b't', b'p'], first
            assert first[0][0] < first[1][0] < cell and first[0][1][b'i'] == first[1][1][b'i']

            resize_results = []
            if terminal_resize:
                current_width = 100
                for next_width in (8, 100):
                    start = len(output)
                    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack('HHHH', 76, next_width, 0, 0))
                    os.kill(process.pid, signal.SIGWINCH)
                    placement = read_frame(master, output, b'a=p,U=1,i=', start)
                    read_frame(master, output, CELL, placement)
                    read_frame(master, output, SYNC_END, placement)
                    updates = controls(output, start)
                    uploads = [fields for _, fields in updates if fields[b'a'] == b't']
                    placement_deletes = [fields for _, fields in updates if fields[b'a'] == b'd' and fields.get(b'd') == b'i']
                    placements = [fields for _, fields in updates if fields[b'a'] == b'p']
                    assert not uploads and len(placement_deletes) == 1 and len(placements) == 1, updates
                    assert placement_deletes[0][b'i'] == first[0][1][b'i'] == placements[0][b'i'], updates
                    if next_width < current_width:
                        assert int(placements[0][b'c']) < int(first[1][1][b'c']), (first[1][1], placements[0])
                    else:
                        assert int(placements[0][b'c']) == int(first[1][1][b'c']), (first[1][1], placements[0])
                    resize_results.append({'terminal_width': next_width,
                                           'columns': int(placements[0][b'c']),
                                           'rows': int(placements[0][b'r']),
                                           'uploads': len(uploads),
                                           'placement_updates': len(placements)})
                    current_width = next_width

        else:
            start = len(output)
            os.write(master, b'\x15')
            read_frame(master, output, SYNC_END, start)

        input_char = b'x'
        for _ in range(redraw_count):
            start = len(output)
            os.write(master, input_char)
            read_frame(master, output, SYNC_END, start)
        if expect_image:
            assert len(controls(output)) == (6 if terminal_resize else 2), controls(output)

            start = len(output)
            os.write(master, b'\x15\x0f')
            read_frame(master, output, b'a=d,d=I,', start)
            first_delete = controls(output)[-1]
            assert start <= output.find(SYNC_END, start) < first_delete[0]
            assert first_delete[1][b'i'] == first[0][1][b'i']

            start = len(output)
            os.write(master, b'\x0f')
            read_frame(master, output, SYNC_END, read_frame(master, output, CELL, start))
        else:
            start = len(output)
            os.write(master, b'\x15')
            read_frame(master, output, SYNC_END, start)

        if overlay_probe:
            start = len(output)
            os.write(master, b'/tmux-image-probe-overlay\r')
            covered = read_frame(master, output, b'TMUX_IMAGE_OVERLAY', start)
            read_frame(master, output, b'a=d,d=I,', covered)
            assert CELL not in output[covered:]

            start = len(output)
            os.write(master, b'\x1b')
            restored = read_frame(master, output, CELL, start)
            read_frame(master, output, SYNC_END, restored)

        if lifecycle:
            start = len(output)
            os.write(master, b'/reload\r')
            reloaded = read_frame(master, output, b'Reloaded keybindings, extensions', start)
            read_frame(master, output, SYNC_END, reloaded)
            assert [fields[b'a'] for _, fields in controls(output)] == [b't', b'p', b'd', b't', b'p']

            start = len(output)
            os.write(master, b'/new\r')
            started = read_frame(master, output, b'New session started', start)
            deletion = read_frame(master, output, b'a=d,d=I,', started)
            read_frame(master, output, b'\x1b\\', deletion)
            assert started < output.find(SYNC_END, started) < deletion
            assert CELL not in output[started:]

        if switch_session:
            start = len(output)
            os.write(master, b'/tmux-image-probe-switch empty\r')
            deletion = read_frame(master, output, b'a=d,d=I,', start)
            read_frame(master, output, b'\x1b\\', deletion)
            empty = read_frame(master, output, b'TMUX_PROBE_EMPTY_SESSION', start)
            read_frame(master, output, SYNC_END, empty)
            assert CELL not in output[start:]
            assert start <= output.find(SYNC_END, start) < deletion

            start = len(output)
            os.write(master, b'\x15/tmux-image-probe-switch history\r')
            marker = b'TMUX_PROBE_RESTORED_TREE' if env.get('PI_TMUX_IMAGE_TREE') == '1' else b'Resumed session'
            read_frame(master, output, marker, start)
            restored = read_frame(master, output, CELL, start)
            read_frame(master, output, SYNC_END, restored)

        os.write(master, b'\x04')
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline and process.poll() is None:
            if select.select([master], [], [], 0.15)[0]:
                try:
                    output.extend(os.read(master, 65536))
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break
        assert process.wait(timeout=2) == 0
        frames = controls(output)
        actions = [fields[b'a'].decode() for _, fields in frames]
        if expect_image:
            previews = 3 if overlay_probe or switch_session else 2
            expected_actions = (
                ['t', 'p', 'd', 'p', 'd', 'p', 'd', 't', 'p', 'd']
                if terminal_resize else ['t', 'p', 'd'] * previews
            )
            assert actions == expected_actions, actions
            assert len({fields[b'i'] for _, fields in frames}) == 1
            assert all(fields.get(b'd') in ({b'I', b'i'} if terminal_resize else {b'I'})
                       for _, fields in frames if fields[b'a'] == b'd')
        else:
            assert not actions and CELL not in output, actions
        events = [json.loads(line) for line in log.read_text().splitlines()]
        reads = sum(entry['event'] == 'read' for entry in events)
        assert reads == (0 if replay else 1)
        if switch_session:
            assert [(entry['target'], entry['cancelled']) for entry in events if entry['event'] == 'switch'] == [
                ('empty', False), ('history', False),
            ]
        assert any(entry['event'] == 'result' and entry['kinds'] == ['text', 'image'] for entry in events)
        return {
            'actions': actions,
            'tool_executions': reads,
            'unchanged_redraws': redraw_count if expect_image else 0,
            'input_frames': redraw_count,
            'terminal_resize': resize_results if expect_image and terminal_resize else [],
        }
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=2)
        if slave is not None:
            os.close(slave)
        os.close(master)


def run_real_tmux(prototype, mode, root, scenario):
    command, env, log = prepare(prototype, mode, root, {}, True)
    del env['TMUX']
    del env['TMUX_PANE']
    env['PATH'] = os.environ['PATH']
    env['TERM'] = 'xterm-256color'
    env['LC_ALL'] = 'en_US.UTF-8'
    binary = shutil.which('tmux')
    assert binary, 'tmux is required for --real-tmux'
    terminfo = root / 'terminfo'
    terminfo.mkdir()
    ghostty_entry = subprocess.run(['infocmp', 'xterm-256color'], check=True, capture_output=True, text=True).stdout
    assert 'xterm-256color|' in ghostty_entry, ghostty_entry[:200]
    ghostty_entry = ghostty_entry.replace('xterm-256color|', 'xterm-ghostty|', 1)
    entry_source = root / 'xterm-ghostty.src'
    entry_source.write_text(ghostty_entry)
    subprocess.run(['tic', '-x', '-o', str(terminfo), str(entry_source)], check=True, capture_output=True)
    socket = str(root / 'tmux.sock')

    def tmux(*args, check=True):
        return subprocess.run(
            [binary, '-S', socket, *args], cwd=root, env=env,
            capture_output=True, check=check, timeout=5,
        ).stdout

    def attach(term='xterm-ghostty'):
        master, slave = pty.openpty()
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 76, 140, 0, 0))
            process = subprocess.Popen(
                [binary, '-S', socket, '-u', '-T', 'RGB', 'attach-session', '-t', 'probe'],
                env=dict(env, TERM=term, **({'TERMINFO': str(terminfo)} if term == 'xterm-ghostty' else {})), cwd=root, stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
            )
        except BaseException:
            os.close(master)
            raise
        finally:
            os.close(slave)
        clients.append((process, master))
        deadline = time.monotonic() + 4
        while not tmux('list-clients', '-F', '#{client_name}'):
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.025)
        return master

    def launch(pane, launch_command):
        tmux('send-keys', '-t', pane, '-l', shlex.join(launch_command))
        tmux('send-keys', '-t', pane, 'Enter')

    def observe_upload(master, output, start=0):
        placement = read_frame(master, output, b'a=p,U=1,i=', start)
        cell = read_frame(master, output, CELL, placement)
        sent = [(match.start(), match[1]) for match in APC.finditer(output, start)]
        assert len(sent) == 2 and sent[0][0] < sent[1][0] < cell, sent
        assert sent[0][1].startswith(b'a=t,') and sent[1][1].startswith(b'a=p,'), sent
        image_id = re.search(rb',i=(\d+)', sent[0][1])[1]
        assert b',i=' + image_id + b',' in sent[1][1]
        return image_id

    def expand(master, output, pane, start=0):
        tmux('send-keys', '-t', pane, 'C-o')
        return observe_upload(master, output, start)

    def end_preview(master, output, pane, image_id, key):
        start = len(output)
        tmux('send-keys', '-t', pane, key)
        deletion = b'a=d,d=I,i=' + image_id + b','
        at = read_frame(master, output, deletion, start)
        read_frame(master, output, b'\x1b\\', at)
        sent = [match[1] for match in APC.finditer(output, start)]
        assert len(sent) == 1 and sent[0].startswith(deletion), sent

    def verify_read(path):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if path.exists():
                events = [json.loads(line) for line in path.read_text().splitlines() if line.endswith('}')]
                if any(entry['event'] == 'result' and 'image' in entry['kinds'] for entry in events):
                    assert sum(entry['event'] == 'read' for entry in events) == 1
                    return
            time.sleep(0.05)
        raise AssertionError(f'No final PNG result from {path.name}')

    clients = []
    output = bytearray()
    try:
        tmux('-f', '/dev/null', 'new-session', '-d', '-s', 'probe', '/bin/sh')
        tmux('set-option', '-g', 'allow-passthrough', 'on')
        assert tmux('show-options', '-Apqv', '-t', 'probe:0.0', 'allow-passthrough').strip() == b'on'
        if scenario == 'passthrough-off':
            tmux('set-option', '-g', 'allow-passthrough', 'off')
        left_pane = tmux('display-message', '-pt', 'probe:0.0', '#{pane_id}').decode().strip()
        hidden_capture = root / 'hidden-pane-output.bin'
        if scenario == 'hidden-pane-refresh':
            pane_and_window = tmux('new-window', '-dP', '-F', '#{pane_id}\t#{window_id}', '-t', 'probe', '/bin/sh').decode().strip().split('\t')
            left_pane, hidden_window = pane_and_window
        if scenario in ('split', 'vertical'):
            right_root = root / 'right'
            right_command, _, right_log = prepare(prototype, mode, right_root, {}, True)
            right_pane = tmux(
                'split-window', '-vdP' if scenario == 'vertical' else '-hdP', '-F', '#{pane_id}', '-t', left_pane, '-c', str(right_root), '/bin/sh',
            ).decode().strip()
        master = attach('xterm-256color' if scenario == 'unsupported-terminal' else 'xterm-ghostty')
        if scenario == 'multiple-clients':
            attach()
            assert len(tmux('list-clients', '-F', '#{client_name}').splitlines()) == 2
        if scenario == 'hidden-pane-refresh':
            tmux('pipe-pane', '-O', '-t', left_pane, 'cat > ' + shlex.quote(str(hidden_capture)))
        launch(left_pane, command)
        if scenario == 'hidden-pane-refresh':
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and (not hidden_capture.exists() or DONE not in hidden_capture.read_bytes()):
                time.sleep(0.025)
            assert hidden_capture.exists() and DONE in hidden_capture.read_bytes(), 'hidden Pi process did not finish'
        else:
            read_frame(master, output, DONE)
        if scenario == 'hidden-pane-refresh':
            tmux('send-keys', '-t', left_pane, 'C-o')
            time.sleep(0.25)
            hidden_bytes = hidden_capture.read_bytes()
            assert not list(APC.finditer(hidden_bytes)) and CELL not in hidden_bytes, hidden_bytes[-2000:]
            tmux('select-window', '-t', hidden_window)
            start = len(output)
            tmux('send-keys', '-t', left_pane, '-l', '/tmux-image-refresh')
            tmux('send-keys', '-t', left_pane, 'Enter')
            restored_id = observe_upload(master, output, start)
            end_preview(master, output, left_pane, restored_id, 'C-d')
            verify_read(log)
            return {'hidden_pane_graphics': 0, 'manual_visibility_refresh': True,
                    'tool_executions': 1}
        if scenario == 'runtime-passthrough-config':
            tmux('set-option', '-g', 'allow-passthrough', 'off')
            start = len(output)
            tmux('send-keys', '-t', left_pane, 'C-o')
            deadline = time.monotonic() + 0.5
            while time.monotonic() < deadline:
                readable, _, _ = select.select([master], [], [], deadline - time.monotonic())
                if not readable:
                    break
                output.extend(os.read(master, 65536))
            assert not list(APC.finditer(output, start)) and CELL not in output[start:], output[start:]
            verify_read(log)

            tmux('set-option', '-g', 'allow-passthrough', 'on')
            start = len(output)
            tmux('send-keys', '-t', left_pane, '-l', '/tmux-image-refresh')
            tmux('send-keys', '-t', left_pane, 'Enter')
            restored_id = observe_upload(master, output, start)
            end_preview(master, output, left_pane, restored_id, 'C-d')
            verify_read(log)
            return {'passthrough_off_graphics': 0, 'manual_refresh_after_reenable': True,
                    'tool_executions': 1, 'active_resource_during_config_change': False}
        if scenario == 'runtime-passthrough-existing':
            image_id = expand(master, output, left_pane)
            tmux('set-option', '-g', 'allow-passthrough', 'off')
            start = len(output)
            tmux('send-keys', '-t', left_pane, '-l', '/tmux-image-refresh')
            tmux('send-keys', '-t', left_pane, 'Enter')
            deadline = time.monotonic() + 0.75
            while time.monotonic() < deadline:
                readable, _, _ = select.select([master], [], [], deadline - time.monotonic())
                if not readable:
                    break
                output.extend(os.read(master, 65536))
            assert not list(APC.finditer(output, start)), 'refresh while blocked emitted graphics'

            tmux('set-option', '-g', 'allow-passthrough', 'on')
            start = len(output)
            tmux('send-keys', '-t', left_pane, '-l', '/tmux-image-refresh')
            tmux('send-keys', '-t', left_pane, 'Enter')
            placement = read_frame(master, output, b'a=p,U=1,i=', start)
            restored = read_frame(master, output, CELL, placement)
            graphics = [
                dict(item.split(b'=', 1) for item in match.group(1).split(b','))
                for match in APC.finditer(output, start)
            ]
            actions = [fields.get(b'a') for fields in graphics]
            assert actions[:3] == [b'd', b't', b'p'], actions
            assert b'i=' + image_id + b',' in output[start:placement], output[start:placement]
            end_preview(master, output, left_pane, image_id, 'C-d')
            verify_read(log)
            return {'off_refresh_graphics': 0, 'same_client_recovery': True,
                    'delete_before_reupload': True, 'image_id_preserved': True,
                    'tool_executions': 1}
        if scenario == 'settings-toggle':
            image_id = expand(master, output, left_pane)
            verify_read(log)
            start = len(output)
            tmux('send-keys', '-t', left_pane, '-l', '/settings')
            tmux('send-keys', '-t', left_pane, 'Enter')
            read_frame(master, output, b'Show images', start)
            assert not list(APC.finditer(output, start)), 'opening settings changed image resources'
            tmux('send-keys', '-t', left_pane, 'Down')
            tmux('send-keys', '-t', left_pane, 'Enter')
            deleted = read_frame(master, output, b'a=d,d=I,i=' + image_id + b',', start)
            off_commands = [match[1] for match in APC.finditer(output, start)]
            assert len(off_commands) == 1 and off_commands[0].startswith(b'a=d,d=I,'), off_commands
            tmux('send-keys', '-t', left_pane, 'C-c')
            off_start = len(output)
            deadline = time.monotonic() + 0.5
            while time.monotonic() < deadline:
                readable, _, _ = select.select([master], [], [], deadline - time.monotonic())
                if not readable:
                    break
                output.extend(os.read(master, 65536))
            assert not list(APC.finditer(output, off_start)) and CELL not in output[off_start:]
            assert b'TMUX_IMAGE_PROBE_RESULT' in tmux('capture-pane', '-p', '-t', left_pane)

            start = len(output)
            tmux('send-keys', '-t', left_pane, '-l', '/settings')
            tmux('send-keys', '-t', left_pane, 'Enter')
            read_frame(master, output, b'Show images', start)
            tmux('send-keys', '-t', left_pane, 'Down')
            tmux('send-keys', '-t', left_pane, 'Enter')
            tmux('send-keys', '-t', left_pane, 'C-c')
            restored_id = observe_upload(master, output, start)
            assert restored_id == image_id, (image_id, restored_id)
            assert b'Show images' not in tmux('capture-pane', '-p', '-t', left_pane)
            return {'settings_off_targeted_delete': True, 'settings_on_reuploaded': True,
                    'same_tool_execution': True, 'image_id_reused_after_delete': True}
        if scenario in ('passthrough-off', 'unsupported-terminal', 'multiple-clients'):
            start = len(output)
            tmux('send-keys', '-t', left_pane, 'C-o')
            deadline = time.monotonic() + 0.5
            while time.monotonic() < deadline:
                readable, _, _ = select.select([master], [], [], deadline - time.monotonic())
                if not readable:
                    break
                output.extend(os.read(master, 65536))
            assert not list(APC.finditer(output, start)) and CELL not in output[start:], output[start:]
            verify_read(log)
            return {'fallback_without_graphics': True, 'probe_rejection': scenario, 'tool_executions': 1}
        left_id = expand(master, output, left_pane)
        verify_read(log)
        if scenario == 'resize':
            right_pane = tmux(
                'split-window', '-hdP', '-F', '#{pane_id}', '-t', left_pane, '-c', str(root), '/bin/sh',
            ).decode().strip()
            resize_start = len(output)
            tmux('resize-pane', '-t', left_pane, '-x', '8')
            resize_at = read_frame(master, output, b'a=p,U=1,i=', resize_start)
            read_frame(master, output, CELL, resize_at)
            resized = [
                (match.start(), dict(item.split(b'=', 1) for item in match[1].split(b',')))
                for match in APC.finditer(output, resize_start)
            ]
            uploads = [fields for _, fields in resized if fields[b'a'] == b't']
            placements = [fields for _, fields in resized if fields[b'a'] == b'p']
            placement_deletes = [fields for _, fields in resized if fields[b'a'] == b'd' and fields.get(b'd') == b'i']
            assert not uploads and len(placements) == 1 and len(placement_deletes) == 1, resized
            assert placements[0][b'i'] == left_id and placement_deletes[0][b'i'] == left_id, resized
            original_place = next(
                dict(item.split(b'=', 1) for item in match[1].split(b','))
                for match in APC.finditer(output[:resize_start])
                if match[1].startswith(b'a=p,')
            )
            assert int(placements[0][b'c']) < int(original_place[b'c']), (original_place, placements[0])
            assert not list(DCS.finditer(tmux('capture-pane', '-p', '-t', right_pane))), 'graphics reached the neighboring pane'
            end_preview(master, output, left_pane, left_id, 'C-d')
            return {
                'original_placement': {key.decode(): value.decode() for key, value in original_place.items()},
                'resized_placement': {key.decode(): value.decode() for key, value in placements[0].items()},
                'resize_uploads': len(uploads),
                'placement_updates': len(placements),
                'targeted_placement_deletes': len(placement_deletes),
                'neighbor_pane_graphics': 0,
                'tool_executions': 1,
            }
        if scenario in ('split', 'vertical'):
            start = len(output)
            tmux('select-pane', '-t', right_pane)
            launch(right_pane, ['env', f'PI_TMUX_IMAGE_PROBE_LOG={right_log}', *right_command])
            verify_read(right_log)
            read_frame(master, output, DONE, start)
            right_id = expand(master, output, right_pane, start)
            assert left_id != right_id
            tmux('select-pane', '-t', left_pane)
            end_preview(master, output, left_pane, left_id, 'C-d')
            tmux('select-pane', '-t', right_pane)
            end_preview(master, output, right_pane, right_id, 'C-d')
            return {'distinct_ids': True, 'targeted_deletes': 2, 'tool_executions': 2}
        if scenario == 'reattach':
            tmux('detach-client', '-s', 'probe')
            assert not tmux('list-clients', '-F', '#{client_name}')
            master = attach()
            output = bytearray()
            read_frame(master, output, CELL)
            assert not list(APC.finditer(output)), 'unexpected automatic re-upload'
            start = len(output)
            tmux('send-keys', '-t', left_pane, '-l', '/tmux-image-refresh')
            tmux('send-keys', '-t', left_pane, 'Enter')
            restored_id = observe_upload(master, output, start)
            assert restored_id != left_id
            end_preview(master, output, left_pane, restored_id, 'C-d')
            sent = [match[1] for match in APC.finditer(output)]
            assert all(b',i=' + left_id + b',' not in fields for fields in sent), sent
            verify_read(log)
            return {'automatic_upload': False, 'manual_refresh_reuploads': True,
                    'old_id_addressed_on_new_client': False, 'tool_executions': 1}

        end_preview(master, output, left_pane, left_id, 'C-d')
        return {'forwarded': ['a=t', 'a=p', 'a=d'], 'upload_before_placeholder': True, 'tool_executions': 1}
    finally:
        tmux('kill-server', check=False)
        for client, master in clients:
            if client.poll() is None:
                client.kill()
            client.wait(timeout=5)
            os.close(master)


def run_demo(prototype, mode, root, split=None, navigation=None, tui_mode='fullscreen'):
    if not os.isatty(0) or os.environ.get('TMUX'):
        raise SystemExit('Run --demo from an interactive terminal outside tmux')
    binary = shutil.which('tmux')
    if not binary:
        raise SystemExit('tmux is required')
    cancel_demo = mode == 'cancel'
    passthrough_demo = mode == 'passthrough'
    actual_mode = 'fullscreen' if cancel_demo else (tui_mode if passthrough_demo else mode)
    command, env, _ = prepare(prototype, actual_mode, root, {}, True)
    # `prepare()` prepends a synthetic tmux shim for isolated PTY tests. A live
    # multi-pane demo must probe the real pane ID, or every pane after %0 is
    # rejected as an invalid target by the shim.
    env['PATH'] = os.environ.get('PATH', '/usr/bin:/bin')
    if cancel_demo:
        (root / 'fixture.png').write_bytes(png_fixture(padding=170_000))
        (root / 'fixture-next.png').write_bytes(png_fixture(reverse=True))
        env['PI_TMUX_IMAGE_PROBE_CHUNK_DELAY_MS'] = '30'
    if navigation:
        configure_navigation(command, env, root, tree=navigation == 'tree')
    env.pop('TMUX')
    env.pop('TMUX_PANE')
    env['TERM'] = os.environ.get('TERM', 'xterm-256color')
    env['TERM_PROGRAM'] = os.environ.get('TERM_PROGRAM', '')
    env['LC_ALL'] = 'en_US.UTF-8'
    tmux = [binary, '-u', '-S', str(root / 'tmux.sock')]
    client = None
    split_capture_paths = {}
    split_log_paths = {}
    split_live_trace = None
    split_live_message = None
    try:
        # Real tmux can drop graphics emitted before a client is attached. Start
        # all Pi panes only after the supported Ghostty client is verified.
        launch_after_attach = passthrough_demo or bool(split)
        first_pane_command = None if launch_after_attach else (
            'exec ' + shlex.join(with_demo_environment(env, command))
        )
        subprocess.run(
            [*tmux, '-f', '/dev/null', 'new-session', '-d', '-s', 'probe']
            + ([] if launch_after_attach else [first_pane_command]),
            env=env, cwd=root, check=True,
        )
        if passthrough_demo:
            for name in ('TERM_PROGRAM', 'PI_TMUX_IMAGE_PROTOTYPE'):
                value = env.get(name)
                if value:
                    subprocess.run([*tmux, 'set-environment', '-g', name, value], env=env, check=True)
        passthrough_value = 'all' if split else 'on'
        subprocess.run([*tmux, 'set-option', '-g', 'allow-passthrough', passthrough_value], env=env, check=True)
        if passthrough_demo:
            subprocess.run(
                [*tmux, 'bind-key', 'P', 'set-option', '-g', 'allow-passthrough', 'off'],
                env=env, check=True,
            )
            subprocess.run(
                [*tmux, 'bind-key', 'O', 'set-option', '-g', 'allow-passthrough', 'on'],
                env=env, check=True,
            )
        if cancel_demo:
            raw = root / 'graphics.raw'
            pane = subprocess.run([*tmux, 'display-message', '-pt', 'probe:0.0', '#{pane_id}'],
                                  env=env, capture_output=True, check=True, text=True).stdout.strip()
            subprocess.run([*tmux, 'pipe-pane', '-O', '-t', pane, 'cat >> ' + shlex.quote(str(raw))],
                           env=env, check=True)
        if split:
            second = root / 'second'
            second_command, second_env, log = prepare(prototype, mode, second, {}, True)
            (second / 'fixture.png').write_bytes(png_fixture(reverse=True))
            second_env['PATH'] = os.environ.get('PATH', '/usr/bin:/bin')
            second_env['TERM_PROGRAM'] = env.get('TERM_PROGRAM', '')
            launch = with_demo_environment(second_env, second_command)
            first_pane = subprocess.run(
                [*tmux, 'display-message', '-pt', 'probe:0.0', '#{pane_id}'],
                env=env, capture_output=True, check=True, text=True,
            ).stdout.strip()
            second_pane = subprocess.run(
                [*tmux, 'split-window', '-P', '-F', '#{pane_id}',
                 '-v' if split == 'vertical' else '-h', '-t', first_pane,
                 '-c', str(second), *([] if launch_after_attach else ['exec ' + shlex.join(launch)])],
                env=env, capture_output=True, check=True, text=True,
            ).stdout.strip()
            for name, pane in (('first', first_pane), ('second', second_pane)):
                capture = root / f'{name}-pane.raw'
                split_capture_paths[name] = capture
                split_log_paths[name] = root / ('read.jsonl' if name == 'first' else 'second/read.jsonl')
                subprocess.run(
                    [*tmux, 'pipe-pane', '-O', '-t', pane, 'cat >> ' + shlex.quote(str(capture))],
                    env=env, check=True,
                )
        print('Ctrl+O toggles the PNG. Ctrl+D exits the current Pi pane.', flush=True)
        if split:
            print('SPLIT DEMO: both panes run independent image reads. Each output will be expanded automatically; '
                  'the second pane shows reversed quadrants. On exit, per-pane graphics counters will be printed.', flush=True)
        if passthrough_demo:
            print('PASSTHROUGH DEMO: with the image visible, press Ctrl+B then P to turn passthrough off. '
                  'Run /tmux-image-refresh and confirm no new image commands are emitted. '
                  'Press Ctrl+B then O to restore passthrough, then run /tmux-image-refresh; '
                  'the old image ID must be deleted before the PNG is retransmitted and placed. '
                  'The overlay may remain visible while passthrough is off. Ctrl+D exits.', flush=True)
        if cancel_demo:
            print('CANCEL DEMO: automatically expands the large PNG, cancels its upload, then reads a second PNG.', flush=True)
        if navigation:
            print('With the image visible, run /tmux-image-probe-switch empty, then clear the editor '
                  'with Ctrl+U and run /tmux-image-probe-switch history.', flush=True)
        outer_capture = root / 'outer-terminal.raw'
        outer_master, outer_slave = pty.openpty()
        try:
            window_size = fcntl.ioctl(0, termios.TIOCGWINSZ, b'\0' * 8)
            fcntl.ioctl(outer_slave, termios.TIOCSWINSZ, window_size)
        except OSError:
            fcntl.ioctl(outer_slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 80, 0, 0))
        outer_log = outer_capture.open('wb')
        relay_stop = threading.Event()
        input_termios = termios.tcgetattr(0)
        tty.setraw(0)

        def relay_outer_client():
            while not relay_stop.is_set():
                try:
                    data = os.read(outer_master, 65536)
                except OSError:
                    break
                if not data:
                    break
                outer_log.write(data)
                outer_log.flush()
                view = memoryview(data)
                while view:
                    try:
                        written = os.write(1, view)
                    except OSError:
                        relay_stop.set()
                        return
                    view = view[written:]

        relay_thread = threading.Thread(target=relay_outer_client, daemon=True)
        relay_thread.start()

        def relay_outer_input():
            while not relay_stop.is_set():
                if not select.select([0], [], [], 0.1)[0]:
                    continue
                try:
                    data = os.read(0, 4096)
                    if not data:
                        return
                    os.write(outer_master, data)
                except OSError:
                    return

        input_thread = threading.Thread(target=relay_outer_input, daemon=True)
        input_thread.start()
        client = subprocess.Popen(
            [*tmux, '-T', 'RGB', 'attach-session', '-t', 'probe'],
            env=env, stdin=outer_slave, stdout=outer_slave, stderr=outer_slave,
            start_new_session=True,
        )
        os.close(outer_slave)
        # Pi may finish its offline read before the asynchronous attach process
        # is visible to `list-clients`. Do not let the harness trigger the
        # one-shot capability probe until Ghostty is attached and verified.
        deadline = time.monotonic() + 10
        client_info = ''
        while time.monotonic() < deadline:
            client_info = subprocess.run(
                [*tmux, 'list-clients', '-F', '#{client_tty}\t#{client_termname}\t#{window_id}'],
                env=env, capture_output=True, check=True, text=True,
            ).stdout.strip()
            if client_info:
                break
            if client.poll() is not None:
                raise RuntimeError(f'tmux client exited before attach completed: {client.returncode}')
            time.sleep(0.05)
        else:
            raise TimeoutError('Ghostty client did not attach to the isolated tmux server')
        client_rows = [line.split('\t') for line in client_info.splitlines()]
        client_terminal = client_rows[0][1] if len(client_rows) == 1 and len(client_rows[0]) == 3 else ''
        ghostty_identity = env.get('TERM_PROGRAM', '').lower() == 'ghostty'
        supported_terminal = client_terminal == 'xterm-ghostty' or (
            client_terminal == 'xterm-256color' and ghostty_identity
        )
        if len(client_rows) != 1 or len(client_rows[0]) != 3 or not supported_terminal:
            raise SystemExit(
                'Image preview disabled: expected one xterm-ghostty client, or xterm-256color with '
                f'TERM_PROGRAM=Ghostty; got clients={client_info!r}, '
                f'TERM_PROGRAM={env.get("TERM_PROGRAM", "")!r}.'
            )
        passthrough = subprocess.run(
            [*tmux, 'show-options', '-Apqv', '-t', 'probe:0.0', 'allow-passthrough'],
            env=env, capture_output=True, check=True, text=True,
        ).stdout.strip()
        app_terminal = subprocess.run(
            [*tmux, 'show-environment', '-g', 'TERM_PROGRAM'],
            env=env, capture_output=True, check=True, text=True,
        ).stdout.strip()
        subprocess.run(
            [*tmux, 'display-message', '-d', '7000',
             f'client={client_info}; allow-passthrough={passthrough}; server-env={app_terminal}'],
            env=env, check=True,
        )
        if passthrough not in ('on', 'all'):
            raise SystemExit(f'Image preview disabled: allow-passthrough is {passthrough!r}, expected on/all.')
        if launch_after_attach:
            if not split:
                first_pane = subprocess.run(
                    [*tmux, 'display-message', '-pt', 'probe:0.0', '#{pane_id}'],
                    env=env, capture_output=True, check=True, text=True,
                ).stdout.strip()
            pane_launches = [(first_pane, root, env, command)]
            if split:
                pane_launches.append((second_pane, second, second_env, second_command))
            for pane, pane_root, pane_env, pane_command in pane_launches:
                launch = [*tmux, 'respawn-pane', '-k', '-t', pane, '-c', str(pane_root)]
                for name in DEMO_ENV_NAMES:
                    value = pane_env.get(name)
                    if value:
                        launch.extend(['-e', f'{name}={value}'])
                launch.append('exec ' + shlex.join(pane_command))
                subprocess.run(launch, env=env, check=True)
        if split:
            panes = subprocess.run(
                [*tmux, 'list-panes', '-F', '#{pane_id}'],
                env=env, capture_output=True, check=True, text=True,
            ).stdout.splitlines()
            for pane in panes:
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    visible = subprocess.run(
                        [*tmux, 'capture-pane', '-p', '-t', pane],
                        env=env, capture_output=True, check=True,
                    ).stdout
                    if DONE in visible:
                        break
                    if client.poll() is not None:
                        raise RuntimeError(f'tmux client exited before split probe completed: {client.returncode}')
                    time.sleep(0.05)
                else:
                    raise TimeoutError(f'Pi pane {pane} did not complete the image read')
                subprocess.run([*tmux, 'send-keys', '-t', pane, 'C-o'], env=env, check=True)
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                app = {name: summarize_split_log(path) for name, path in split_log_paths.items()}
                if all(summary['expanded_render_seen'] for summary in app.values()):
                    break
                if client.poll() is not None:
                    break
                time.sleep(0.05)
            graphics = {name: summarize_split_pane(path) for name, path in split_capture_paths.items()}
            split_live_trace = {
                name: {'app': app[name], 'graphics': graphics[name]} for name in split_capture_paths
            }
            if not all(summary['expanded_render_seen'] for summary in app.values()):
                split_live_message = (
                    'SPLIT DEMO INCOMPLETE: at least one pane did not confirm an expanded image render. '
                    'Focus that pane and press Ctrl+O once; zero graphics counters alone do not prove a renderer failure.'
                )
            elif not all(
                summary['uploads']
                and summary['placements']
                and summary['virtual_placements_default_id']
                and summary['placeholder_cells']
                and summary['placeholder_foreground_colors']
                and summary['placeholder_color_resets']
                for summary in graphics.values()
            ):
                split_live_message = (
                    'SPLIT GRAPHICS INCOMPLETE: inspect per-pane placement IDs and placeholder colors in SPLIT TRACE.'
                )
            else:
                split_live_message = 'SPLIT GRAPHICS EMITTED: both panes wrote uploads, default-id placements, and placeholders.'
        if cancel_demo:
            def pane_text():
                return subprocess.run([*tmux, 'capture-pane', '-p', '-t', pane], env=env,
                                      capture_output=True, check=True).stdout

            def wait_until(predicate, message, timeout=15):
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    if predicate():
                        return
                    if client.poll() is not None:
                        raise RuntimeError(f'tmux client exited during cancel demo: {client.returncode}')
                    time.sleep(0.05)
                raise TimeoutError(message)

            wait_until(lambda: DONE in pane_text(), 'initial image tool result did not complete')
            subprocess.run([*tmux, 'send-keys', '-t', pane, 'C-o'], env=env, check=True)
            wait_until(lambda: raw.exists() and b'a=t,f=100,' in raw.read_bytes(), 'large PNG upload did not start')
            time.sleep(0.1)
            before_delete = len(raw.read_bytes())
            subprocess.run([*tmux, 'send-keys', '-t', pane, 'C-o'], env=env, check=True)
            wait_until(lambda: b'a=d,d=I,' in raw.read_bytes()[before_delete:], 'upload cancellation delete was not sent')
            subprocess.run([*tmux, 'send-keys', '-t', pane, 'C-o'], env=env, check=True)
            wait_until(lambda: len(re.findall(rb'a=t,f=100,', raw.read_bytes())) >= 2
                       and b'a=p,U=1,' in raw.read_bytes(),
                       'cancelled image was not re-uploaded and placed')
            subprocess.run([*tmux, 'send-keys', '-t', pane, '-l', 'next image'], env=env, check=True)
            subprocess.run([*tmux, 'send-keys', '-t', pane, 'Enter'], env=env, check=True)
            wait_until(lambda: b'TMUX_IMAGE_PROBE_NEXT_DONE' in pane_text(),
                       'second image tool result did not complete')
            print('CANCEL DEMO COMPLETE: second image read finished. Check the reverse-color PNG in Ghostty; '
                  'press Ctrl+D to exit.', flush=True)
            client.wait()
        else:
            client.wait()
        if split:
            final_trace = {
                name: {
                    'app': summarize_split_log(split_log_paths[name]),
                    'graphics': summarize_split_pane(path),
                } for name, path in split_capture_paths.items()
            }
            outer_trace = summarize_outer_terminal(outer_capture)
            if outer_trace['uploads'] and outer_trace['placements']:
                split_live_message = (
                    'OUTER CLIENT RECEIVED KITTY APC: tmux forwarded upload and placement commands; '
                    'Ghostty raster visibility still requires visual confirmation.'
                )
            else:
                split_live_message = (
                    'OUTER CLIENT DID NOT RECEIVE KITTY APC: pane output had graphics, but tmux did not '
                    'forward both upload and placement commands to its client PTY.'
                )
            print('SPLIT TRACE: ' + json.dumps({
                'while_attached': split_live_trace,
                'after_exit': final_trace,
                'outer_terminal': outer_trace,
            }, sort_keys=True), flush=True)
            print(split_live_message or 'SPLIT DEMO FINISHED.', flush=True)
    finally:
        if client is not None and client.poll() is None:
            client.terminate()
            client.wait(timeout=5)
        if 'relay_stop' in locals():
            relay_stop.set()
            try:
                os.close(outer_master)
            except OSError:
                pass
            relay_thread.join(timeout=2)
            input_thread.join(timeout=1)
            outer_log.close()
            termios.tcsetattr(0, termios.TCSADRAIN, input_termios)
        subprocess.run([*tmux, 'kill-server'], env=env, capture_output=True)


def run_headless(prototype, mode, root):
    command, env, log = prepare(prototype, 'regular', root, {}, True)
    index = command.index('--tui-mode')
    command[index:index + 2] = ['-p'] if mode == 'print' else ['--mode', mode]
    result = subprocess.run(command, cwd=root, env=env, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert DONE in result.stdout
    assert not DCS.search(result.stdout + result.stderr)
    assert not APC.search(result.stdout + result.stderr)
    assert CELL not in result.stdout + result.stderr
    events = [json.loads(line) for line in log.read_text().splitlines()]
    assert sum(event['event'] == 'read' for event in events) == 1
    return {'tool_executions': 1, 'graphics_commands': 0, 'placeholder_cells': 0}


def run_history(prototype, mode, root):
    command, env, log = prepare(prototype, mode, root, {}, True)
    session = root / 'saved.jsonl'
    index = command.index('--no-session')
    command[index:index + 1] = ['--session', str(session)]
    run_pty(command, env, log, root, {})

    def tool_entries():
        entries = [json.loads(line) for line in session.read_text().splitlines()]
        return [entry for entry in entries if entry.get('message', {}).get('role') == 'toolResult']

    before = tool_entries()
    assert len(before) == 1 and any(block['type'] == 'image' for block in before[0]['message']['content'])
    (root / 'fixture.png').unlink()
    replay_log = root / 'resume.jsonl'
    env['PI_TMUX_IMAGE_PROBE_LOG'] = str(replay_log)
    result = run_pty(command[:-1], env, replay_log, root, {}, replay=True)
    assert tool_entries() == before
    return {**result, 'history_tool_result_unchanged': True, 'source_file_removed_before_resume': True}


def configure_navigation(command, env, root, tree=False):
    session = root / 'original.jsonl'
    index = command.index('--no-session')
    command[index:index + 1] = ['--session', str(session)]
    env['PI_TMUX_IMAGE_SWITCH_TARGET'] = str(session.resolve())
    if tree:
        env['PI_TMUX_IMAGE_TREE'] = '1'


def run_session_switch(prototype, mode, root, tree=False):
    command, env, log = prepare(prototype, mode, root, {}, True)
    configure_navigation(command, env, root, tree)
    return run_pty(command, env, log, root, {}, switch_session=True)


def run_disconnect(prototype):
    source = prototype / 'packages/tui/src'
    terminal = json.dumps((source / 'terminal.ts').as_uri())
    graphics = json.dumps((source / 'tmux-image-frame.ts').as_uri())
    fixture = json.dumps(base64.b64encode(png_fixture()).decode())
    program = f"""
        import {{ ProcessTerminal }} from {terminal};
        import {{ TmuxImageFrame }} from {graphics};
        const terminal = new ProcessTerminal();
        const frame = TmuxImageFrame.forPane("%0");
        const component = frame.create({fixture}, 4);
        process.stdout.on("error", (error) => console.error("device:" + error.code));
        frame.beforeFrame(component.render(4), (data) => terminal.write(data));
        process.stdin.once("data", () => {{
            frame.beforeFrame(component.render(2), (data) => terminal.write(data, () => {{
                if (!frame.fail()) return;
                let writes = 0;
                const write = () => writes++;
                frame.beforeFrame(component.render(2), write);
                frame.stop(write);
                console.error("reported:" + frame.failed + ":" + writes);
            }}));
        }});
    """
    master, slave = pty.openpty()
    process = None
    try:
        process = subprocess.Popen(
            [shutil.which('node'), '--input-type=module', '-e', program],
            stdin=subprocess.PIPE, stdout=slave, stderr=subprocess.PIPE,
        )
        os.close(slave)
        slave = None
        output = bytearray()
        placement = read_frame(master, output, b'a=p,U=1,')
        read_frame(master, output, b'\x1b\x1b\\\x1b\\', placement)
        first = controls(output)
        assert [fields[b'a'] for _, fields in first] == [b't', b'p'], first
        os.close(master)
        master = None
        _, error = process.communicate(b'write after disconnect', timeout=6)
        assert process.returncode == 0, error
        device = re.search(rb'device:(EIO|EPIPE|ENXIO)', error)
        assert device and b'reported:true:0' in error, error
        return {'endpoint': 'PTY master closed', 'device_error': device[1].decode(),
                'graphics_commands_before_disconnect': 2, 'new_commands_after_error': 0}
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=2)
        if slave is not None:
            os.close(slave)
        if master is not None:
            os.close(master)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prototype', required=True, type=Path)
    runs = parser.add_mutually_exclusive_group()
    runs.add_argument('--real-tmux', action='store_true')
    runs.add_argument('--resize', action='store_true', help='verify pane narrowing updates placement without re-upload')
    runs.add_argument('--pty-resize', action='store_true', help='verify terminal resize re-places without re-upload')
    runs.add_argument('--headless', action='store_true')
    runs.add_argument('--disconnect', action='store_true')
    runs.add_argument('--history', action='store_true')
    runs.add_argument('--session-switch', action='store_true')
    runs.add_argument('--tree', action='store_true')
    runs.add_argument('--lifecycle', action='store_true', help='verify reload and new-session image handling')
    runs.add_argument('--overlay', action='store_true', help='verify Pi overlay coverage and restore in a synthetic PTY')
    runs.add_argument('--image-order', action='store_true', help='verify mixed text/image order through the host preview API')
    runs.add_argument('--redraw-stress', action='store_true', help='verify 100 input-driven redraws with the image visible')
    runs.add_argument('--demo', choices=('fullscreen', 'regular', 'cancel', 'passthrough'))
    parser.add_argument('--tui-mode', choices=('fullscreen', 'regular'), default='fullscreen',
                        help='TUI mode used by the passthrough visual demo')
    parser.add_argument('--navigation', choices=('session', 'tree'), help='enable saved-session or tree navigation in the visual demo')
    parser.add_argument('--split', choices=('horizontal', 'vertical'), help='start two Pi panes in the visual demo')
    options = parser.parse_args()
    if (options.split or options.navigation) and not options.demo:
        parser.error('--split and --navigation require --demo')
    if options.split and options.navigation:
        parser.error('the navigation demo uses one pane; omit --split')
    cases = [('enabled', {}, True), ('opt-out', {}, False),
             ('show-images-off', {'showImages': False}, True), ('protocol-off', {'images': False}, True)]
    results = {}
    if options.disconnect:
        print(json.dumps(run_disconnect(options.prototype.resolve()), indent=2))
        return
    if options.headless:
        with tempfile.TemporaryDirectory(prefix='pi-host-headless-') as directory:
            for mode in ('print', 'json'):
                results[mode] = run_headless(options.prototype.resolve(), mode, Path(directory) / mode)
        print(json.dumps(results, indent=2))
        return
    if options.demo:
        with tempfile.TemporaryDirectory(prefix='pi-demo-', dir='/tmp') as directory:
            run_demo(options.prototype.resolve(), options.demo, Path(directory), options.split,
                     options.navigation, options.tui_mode)
        return
    if options.real_tmux:
        with tempfile.TemporaryDirectory(prefix='pi-host-', dir='/tmp') as directory:
            for mode in ('fullscreen', 'regular'):
                results[mode] = {
                    scenario: run_real_tmux(options.prototype.resolve(), mode, Path(directory) / f'{mode}-{scenario}', scenario)
                    for scenario in ('single', 'split', 'vertical', 'reattach', 'passthrough-off', 'unsupported-terminal', 'multiple-clients', 'hidden-pane-refresh', 'settings-toggle', 'runtime-passthrough-config', 'runtime-passthrough-existing')
                }
        report = {'host': 'Pi source and real tmux, synthetic outer PTY', 'cases': results}
        evidence = Path(__file__).parents[2] / 'docs' / 'evidence' / 'tmux-image-real-tmux-matrix.json'
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))
        return
    if options.resize:
        with tempfile.TemporaryDirectory(prefix='pi-host-resize-', dir='/tmp') as directory:
            for mode in ('fullscreen', 'regular'):
                results[mode] = run_real_tmux(options.prototype.resolve(), mode, Path(directory) / mode, 'resize')
        report = {'host': 'Pi source and real tmux with synthetic outer PTY', 'resize': results}
        evidence = Path(__file__).parents[2] / 'docs' / 'evidence' / 'tmux-image-resize-real-tmux.json'
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))
        return
    if options.pty_resize:
        with tempfile.TemporaryDirectory(prefix='pi-host-pty-resize-') as directory:
            for mode in ('fullscreen', 'regular'):
                results[mode] = run(options.prototype.resolve(), mode, Path(directory) / mode, {}, True, terminal_resize=True)
        report = {'host': 'Pi source with synthetic tmux PTY resize', 'terminal_resize': results}
        evidence = Path(__file__).parents[2] / 'docs' / 'evidence' / 'tmux-image-pty-resize.json'
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))
        return
    with tempfile.TemporaryDirectory(prefix='pi-host-graphics-') as directory:
        if options.redraw_stress:
            for mode in ('fullscreen', 'regular'):
                active = run(options.prototype.resolve(), mode, Path(directory) / f'{mode}-enabled', {}, True, redraw_count=100)
                baseline = run(options.prototype.resolve(), mode, Path(directory) / f'{mode}-disabled', {}, False, redraw_count=100)
                assert active['input_frames'] == baseline['input_frames'] == 100
                assert active['unchanged_redraws'] == 100 and active['actions'] == ['t', 'p', 'd', 't', 'p', 'd']
                results[mode] = {'enabled': active, 'baseline': baseline,
                                 'graphics_commands_during_100_input_frames': 0}
            report = {'host': 'Pi source with synthetic PTY', 'redraw_stress': results,
                      'cursor_displacement_visual_check': 'not covered by PTY'}
            evidence = Path(__file__).parents[2] / 'docs' / 'evidence' / 'tmux-image-redraw-stress.json'
            evidence.parent.mkdir(parents=True, exist_ok=True)
            evidence.write_text(json.dumps(report, indent=2) + '\n')
            print(json.dumps(report, indent=2))
            return
        if options.image_order:
            for mode in ('fullscreen', 'regular'):
                active = run_image_order(options.prototype.resolve(), mode, Path(directory) / f'{mode}-enabled', True)
                baseline = run_image_order(options.prototype.resolve(), mode, Path(directory) / f'{mode}-disabled', False)
                assert active['model_payload_result_sequence'] == baseline['model_payload_result_sequence']
                assert active['model_payload_content_sequences'] == baseline['model_payload_content_sequences']
                results[mode] = {'enabled': active, 'baseline': baseline,
                                 'model_payload_unchanged': True}
            report = {'host': 'Pi source with synthetic PTY', 'image_order': results}
            evidence = Path(__file__).parents[2] / 'docs' / 'evidence' / 'tmux-image-order-prototype.json'
            evidence.parent.mkdir(parents=True, exist_ok=True)
            evidence.write_text(json.dumps(report, indent=2) + '\n')
            print(json.dumps(report, indent=2))
            return
        if options.session_switch or options.tree:
            for mode in ('fullscreen', 'regular'):
                results[mode] = run_session_switch(options.prototype.resolve(), mode, Path(directory) / mode, tree=options.tree)
            case = 'tree' if options.tree else 'session_switch'
            print(json.dumps({'host': 'Pi source and synthetic PTY', case: results}, indent=2))
            return
        if options.history:
            for mode in ('fullscreen', 'regular'):
                results[mode] = run_history(options.prototype.resolve(), mode, Path(directory) / mode)
            print(json.dumps({'host': 'Pi source and synthetic PTY', 'history': results}, indent=2))
            return
        if options.lifecycle:
            for mode in ('fullscreen', 'regular'):
                results[mode] = run(options.prototype.resolve(), mode, Path(directory) / mode, {}, lifecycle=True)
            print(json.dumps({'host': 'Pi source and synthetic PTY', 'reload_preserves_upload': True,
                              'new_clears_after_frame': True, 'cases': results}, indent=2))
            return
        if options.overlay:
            for mode in ('fullscreen', 'regular'):
                results[mode] = run(options.prototype.resolve(), mode, Path(directory) / mode, {}, overlay_probe=True)
            print(json.dumps({'host': 'Pi source and synthetic PTY', 'overlay': results}, indent=2))
            return
        for mode in ('fullscreen', 'regular'):
            results[mode] = {
                name: run(options.prototype.resolve(), mode, Path(directory) / f'{mode}-{name}', settings, enabled)
                for name, settings, enabled in cases
            }
            assert results[mode]['enabled']['tmux_capability_calls'] in (3, 6), results[mode]['enabled']
            for name in ('opt-out', 'show-images-off', 'protocol-off'):
                assert results[mode][name]['tmux_capability_calls'] == 0, (mode, name, results[mode][name])
    print(json.dumps({'host': 'Pi source with simulated tmux capability environment', 'cases': results}, indent=2))


if __name__ == '__main__':
    main()
