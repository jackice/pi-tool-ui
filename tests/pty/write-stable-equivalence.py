import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from screen import render
from terminal import capture_tui


pi = os.environ.get('PI_BIN') or shutil.which('pi')
assert pi, '需要 Pi 1.6+'
version = subprocess.run([pi, '--version'], capture_output=True, text=True, check=True).stdout.strip()
assert tuple(int(part) for part in version.split('.')[:2]) >= (1, 6), version
workspace = Path(__file__).resolve().parents[3]
repo = workspace / 'pi-tool-ui'
provider = repo / 'tests/pty/write-cases-provider.ts'
CASES = ('success', 'many', 'unicode', 'empty', 'error')


def run(root: Path, case: str, stable: bool) -> dict:
    work = root / f'{case}-{"stable" if stable else "legacy"}'
    work.mkdir()
    (work / 'dir').mkdir()
    agent = work / 'agent'
    agent.mkdir()
    settings = {
        'packages': [str(repo)],
        'toolUi': {
            'enabled': True,
            'tools': {
                'write': {
                    'enabled': True,
                    'layout': 'omp',
                    'stableStreamingViewport': stable,
                    'streamingViewportRows': 12,
                },
            },
        },
    }
    (agent / 'settings.json').write_text(json.dumps(settings))
    log = work / 'events.jsonl'
    session = work / 'session.jsonl'
    env = dict(
        PATH=os.environ['PATH'],
        HOME=str(work),
        TERM='xterm-256color',
        PI_TELEMETRY='0',
        PI_CODING_AGENT_DIR=str(agent),
        PI_WRITE_CASE=case,
        PI_WRITE_STREAM='1',
        PI_WRITE_TOKENS='200',
        PI_TOOL_UI_PROBE_LOG=str(log),
        PI_TOOL_UI_PROBE_RENDER='0',
    )
    output = capture_tui(
        [pi, '--offline', '--no-approve', '--no-mcp',
         '-e', str(provider), '--model', 'tool-ui-probe/local', '--tools', 'write',
         '--session', str(session), 'Run the local write'],
        env, work, b'WRITE_DONE', b'WRITE_DONE', rows=60, cols=80,
    )
    events = [json.loads(line) for line in log.read_text().splitlines()]
    args = None
    result = []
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
    files = {}
    for item in work.iterdir():
        if item.is_file() and item.name not in {'events.jsonl', 'session.jsonl'}:
            files[item.name] = item.read_bytes().hex()
    result = [text.replace(str(work), '<work>') for text in result]
    return {
        'args': args,
        'result': result,
        'files': files,
        'executions': sum(1 for item in events if item.get('event') == 'tool-execution'),
        'screen': '\n'.join(render(output, lines=60)),
        'stderr_tail': output[-2000:].decode(errors='replace'),
    }


with tempfile.TemporaryDirectory(prefix='pi-tool-ui-equiv-') as directory:
    root = Path(directory)
    report = {'pi_version': version, 'cases': {}}
    for case in CASES:
        on = run(root, case, True)
        off = run(root, case, False)
        assert on['args'] == off['args'], (case, 'args', on['args'], off['args'])
        assert on['result'] == off['result'], (case, 'result', on['result'], off['result'])
        assert on['files'] == off['files'], (case, 'files', on['files'], off['files'])
        assert on['executions'] == off['executions'] == 1, (case, on['executions'], off['executions'])
        assert '╭─ Write' in on['screen'], (case, on['stderr_tail'])
        assert '╭─ Write' in off['screen'], (case, off['stderr_tail'])
        report['cases'][case] = {
            'args_equal': True,
            'result_equal': True,
            'files_equal': True,
            'executions': on['executions'],
            'files': sorted(on['files']),
            'result_preview': on['result'][0][:80] if on['result'] else '',
        }
    report['passed'] = True
    out = repo / 'docs/evidence/write-stable-equivalence.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
