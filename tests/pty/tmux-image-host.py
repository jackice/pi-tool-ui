"""Probe Pi's read image path in a PTY. No emulator or tmux server is required.

The TMUX value below selects Pi's tmux capability branch. No client is
attached and this test provides no evidence about tmux forwarding or visuals.
"""

import argparse
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile

from terminal import capture_tui
from tmux_image_fixture import png_fixture


def run_case(pi, provider, root, mode, name, settings, forced_protocol=None, probe_line=False, image_order=False):
    work = root / f'{mode}-{name}'
    agent = work / 'agent'
    agent.mkdir(parents=True)
    (agent / 'settings.json').write_text(json.dumps({'terminal': settings}))
    (work / 'fixture.png').write_bytes(png_fixture())
    (work / 'fixture-next.png').write_bytes(png_fixture(reverse=True))
    log = work / 'events.jsonl'
    env = {
        'PATH': os.environ['PATH'],
        'HOME': str(work),
        'TERM': 'tmux-256color',
        'TMUX': str(work / 'unused.sock') + ',1,0',
        'PI_HYPERLINKS': '0',
        'PI_TELEMETRY': '0',
        'PI_TMUX_IMAGE_PROBE_LOG': str(log),
        'PI_TMUX_IMAGE_PROBE_LINE': '1' if probe_line else '0',
        'PI_TMUX_IMAGE_ORDER_PROBE': '1' if image_order else '0',
    }
    if forced_protocol is not None:
        env['PI_IMAGE_PROTOCOL'] = forced_protocol
    command = [
        pi, '--agent-dir', str(agent), '--offline', '--no-extensions', '--no-mcp',
        '--no-skills', '--no-prompt-templates', '--no-context-files', '--no-session',
        '-e', str(provider), '--model', 'tool-ui-image-probe/local',
        '--tools', 'read,image-order-probe', '--tui-mode', mode,
        'Read the local fixture' if not image_order else 'Run the image order probe',
    ]
    # Drain the final frame because fullscreen may write native graphics after the done marker.
    done_marker = b'TMUX_IMAGE_ORDER_PROBE_DONE' if image_order else b'TMUX_IMAGE_PROBE_DONE'
    # The synthetic tool renders its own ordered blocks and does not emit the
    # read probe's TMUX_IMAGE_PROBE_RESULT marker. Wait for its final text block.
    result_marker = b'ORDER_TEXT_AFTER' if image_order else b'TMUX_IMAGE_PROBE_RESULT'
    output = capture_tui(command, env, work, done_marker, result_marker, key=b'', rows=76)
    events = [json.loads(line) for line in log.read_text().splitlines()]
    if image_order:
        result = next(row for row in events if row['event'] == 'image_order_result')
        assert result['kinds'] == ['text', 'image', 'text', 'image', 'text'], result
        assert result['text'] == ['ORDER_TEXT_BEFORE', 'ORDER_TEXT_MIDDLE', 'ORDER_TEXT_AFTER'], result
        assert len(set(result['imageHashes'])) == 2 and all(len(value) == 64 for value in result['imageHashes']), result
        return {'final': result, 'marker_count': output.count(result_marker)}
    assert sum(row['event'] == 'read' for row in events) == 1, events
    final = next(row for row in events if row['event'] == 'result' and not row['partial'])
    assert final['kinds'] == ['text', 'image'], final
    assert final['mimeTypes'] == ['image/png'], final
    assert final['showImages'] == settings.get('showImages', True), final
    return {
        'final': final,
        'raw_kitty_apc_count': output.count(b'\x1b_G') - output.count(b'\x1b\x1b_G'),
        'native_deletes': len(re.findall(rb'(?<!\x1b)\x1b_Ga=d,', output)),
        'native_uploads': len(re.findall(rb'(?<!\x1b)\x1b_Ga=[tT],', output)),
        'tmux_dcs_count': output.count(b'\x1bPtmux;'),
        'literal_placement_count': output.count(
            b'\x1bPtmux;\x1b\x1b_Ga=p,U=1,q=2,i=66051,c=1,r=1;\x1b\x1b\\\x1b\\'
        ),
        'placeholder_count': output.count(chr(0x10eeee).encode()),
        'line_metrics': next((row for row in events if row['event'] == 'line'), None),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pi', default=shutil.which('pi'))
    args = parser.parse_args()
    if not args.pi:
        parser.error('pi was not found; pass --pi')
    pi = str(Path(args.pi).absolute())
    provider = Path(__file__).with_name('tmux-image-provider.ts').resolve()
    with tempfile.TemporaryDirectory(prefix='pi-tmux-image-probe-') as directory:
        root = Path(directory)
        version = subprocess.run(
            [pi, '--agent-dir', str(root / 'version-agent'), '--offline', '--no-extensions', '--version'],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        observed = {}
        for mode in ('fullscreen', 'regular'):
            cases = {
                'image_order': run_case(pi, provider, root, mode, 'image_order', {}, image_order=True),
                'auto': run_case(pi, provider, root, mode, 'auto', {}),
                'disabled': run_case(pi, provider, root, mode, 'disabled', {'images': False}, 'kitty'),
                'hidden': run_case(pi, provider, root, mode, 'hidden', {'showImages': False}, 'kitty'),
                'setting_kitty': run_case(pi, provider, root, mode, 'setting_kitty', {'images': 'kitty'}),
                'env_kitty': run_case(pi, provider, root, mode, 'env_kitty', {}, 'kitty'),
                'control_line': run_case(pi, provider, root, mode, 'control_line', {}, probe_line=True),
            }
            for name in ('auto', 'disabled', 'hidden'):
                assert cases[name]['native_uploads'] == 0, cases[name]
                assert cases[name]['tmux_dcs_count'] == 0, cases[name]
            for name in ('auto', 'disabled'):
                assert cases[name]['raw_kitty_apc_count'] == 0, cases[name]
            for name in ('setting_kitty', 'env_kitty'):
                assert cases[name]['native_uploads'] > 0, (mode, name, cases[name])
            control = cases['control_line']
            assert control['literal_placement_count'] > 0 and control['placeholder_count'] > 0, control
            metrics = control['line_metrics']
            assert metrics['placeholderWidth'] == 1 and metrics['dcsWidth'] != 0, metrics
            observed[mode] = cases
        report = {'pi_version': version, 'host': 'PTY with simulated tmux detection', 'cases': observed}
        evidence = Path(__file__).parents[2] / 'docs' / 'evidence' / 'tmux-image-order-pty.json'
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(json.dumps({
            'pi_version': version,
            'host': report['host'],
            'cases': {mode: {'image_order': cases['image_order']} for mode, cases in observed.items()},
        }, indent=2) + '\n')
        host_evidence = Path(__file__).parents[2] / 'docs' / 'evidence' / 'tmux-image-host-pty.json'
        host_evidence.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
