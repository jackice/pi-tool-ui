import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from screen import render
from terminal import capture_tui


pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要显式 PI_BIN'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
expected = os.environ.get('PI_EXPECT_VERSION')
assert expected is None or version == expected, (version, expected)
assert version in ('1.7.0', '1.8.0'), f'不支持的 Pi 版本: {version}'
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
provider = repo / 'tests/pty/write-cases-provider.ts'

with tempfile.TemporaryDirectory(prefix='pi-tool-ui-write-ab-') as directory:
    root = Path(directory)
    observed = {}
    for case in ('success', 'overwrite', 'error'):
        for enabled in (False, True):
            work = root / f'{case}-{"on" if enabled else "off"}'
            work.mkdir()
            (work / 'dir').mkdir()
            if case == 'overwrite':
                (work / 'out.txt').write_text('initial\n')
            agent = work / 'agent'
            agent.mkdir()
            settings = {'packages': [str(repo)], 'toolUi': {'enabled': enabled, 'tools': {'write': {'enabled': enabled}}}}
            (agent / 'settings.json').write_text(json.dumps(settings))
            log = work / 'events.jsonl'
            env = dict(PATH=os.environ['PATH'], HOME=str(work), TERM='xterm-256color', PI_TELEMETRY='0',
                       PI_CODING_AGENT_DIR=str(agent), PI_WRITE_CASE=case,
                       PI_TOOL_UI_PROBE_LOG=str(log), PI_TOOL_UI_PROBE_RENDER='0')
            screen = capture_tui([pi, '--offline', '--no-approve', '--no-mcp', '-nc', '--no-session',
                                  '-e', str(provider), '--model', 'tool-ui-probe/local', '--tools', 'write',
                                  '--session', str(work / 'session.jsonl'), 'Run the local write'], env, work, b'WRITE_DONE', b'WRITE_DONE', rows=60)
            events = [json.loads(line) for line in log.read_text().splitlines()]
            args = None
            result = []
            session = work / 'session.jsonl'
            if session.exists():
                for line in session.read_text().splitlines():
                    entry = json.loads(line)
                    message = entry.get('message')
                    if entry.get('type') != 'message' or not isinstance(message, dict):
                        continue
                    if message.get('role') == 'assistant':
                        for block in message.get('content', []):
                            if block.get('type') == 'toolCall' and block.get('name') == 'write':
                                args = block.get('arguments')
                    if message.get('role') == 'toolResult':
                        result = [block.get('text', '') for block in message.get('content', []) if block.get('type') == 'text']
            observed[f'{case}-{"on" if enabled else "off"}'] = {
                'bytes': (work / 'out.txt').read_text() if (work / 'out.txt').exists() else None,
                'executions': sum(1 for item in events if item.get('event') == 'tool-execution'),
                'args': args,
                'result': result,
                'text': '\n'.join(render(screen)),
            }

    for case in ('success', 'overwrite', 'error'):
        on = observed[f'{case}-on']; off = observed[f'{case}-off']
        assert on['bytes'] == off['bytes'], case
        assert on['executions'] == off['executions'] == 1, case
        assert on['args'] == off['args'], case
        assert on['result'] == off['result'], case
        assert '╭─ Write' in on['text'], case
        assert '╭─ Write' not in off['text'], case
    assert observed['success-on']['bytes'] == 'alpha\nbeta\n'
    assert observed['overwrite-on']['bytes'] == 'replaced\n'
    assert observed['error-on']['bytes'] is None and '✗' in observed['error-on']['text']
    evidence = repo / 'docs/evidence/write-product-ab.json'
    evidence.write_text(json.dumps({
        'pi_version': version,
        'success_bytes_args_result_equal': True,
        'overwrite_bytes_args_result_equal': True,
        'error_bytes_args_result_equal': True,
        'runs': 1,
        'card_on': True,
        'card_off': False,
    }, ensure_ascii=False, indent=2) + '\n')
    print('Write 产品 A/B：success/overwrite/error 的 bytes/args/result 一致，各执行 1 次，ON 有卡片、OFF 无')
