from evidence_meta import annotate
#!/usr/bin/env python3
"""I08: pack pi-tool-ui, install tarball, verify extension/types import."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def run(command, cwd, env=None):
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True)


def main():
    with tempfile.TemporaryDirectory(prefix='pi-i08-') as directory:
        work = Path(directory); app = work/'app'; app.mkdir()
        build = run(['npm', 'run', 'build'], ROOT)
        assert build.returncode == 0, build.stderr
        pack = run(['npm', 'pack', '--pack-destination', str(work)], ROOT)
        assert pack.returncode == 0, pack.stderr
        tarball = next(work.glob('*.tgz'))
        digest = hashlib.sha256(tarball.read_bytes()).hexdigest()
        listing = subprocess.run(['tar', '-tzf', str(tarball)], capture_output=True, text=True, check=True).stdout.splitlines()
        assert any(name.endswith('dist/index.js') for name in listing)
        assert any(name.endswith('dist/index.d.ts') for name in listing)
        assert any(name.endswith('package.json') for name in listing)
        (app/'package.json').write_text('{"type":"module"}')
        install = run(['npm', 'install', '--ignore-scripts', '--no-save', '--package-lock=false', str(tarball),
                       '@earendil-works/pi-tui@1.7.0', '@earendil-works/pi-coding-agent@1.7.0'], app)
        assert install.returncode == 0, install.stderr
        env = dict(os.environ)
        imported = run(['node', '--input-type=module', '-e', "import('@jackice/pi-tool-ui').then(m=>console.log(typeof m.default))"], app, env)
        assert imported.returncode == 0 and imported.stdout.strip() == 'function', (imported.stdout, imported.stderr)
        image_imported = run(['node', '--input-type=module', '-e', "import('@jackice/pi-ui/image').then(m=>console.log(typeof m.createImageBudget))"], app, env)
        assert image_imported.returncode == 0 and image_imported.stdout.strip() == 'function', (image_imported.stdout, image_imported.stderr)
        (app/'consumer.ts').write_text("import extension from '@jackice/pi-tool-ui';\nimport { createImageBudget } from '@jackice/pi-ui/image';\nconsole.log(typeof extension, typeof createImageBudget);\n")
        tsc = ROOT/'node_modules/.bin/tsc'
        typed = run([str(tsc), '--noEmit', '--target', 'ES2022', '--module', 'Node16', '--moduleResolution', 'Node16', '--skipLibCheck', 'consumer.ts'], app)
        assert typed.returncode == 0, (typed.stdout, typed.stderr)
        installed = json.loads((app/'node_modules/@jackice/pi-tool-ui/package.json').read_text())
        assert installed['pi']['extensions'] == ['./dist/index.js']
        assert (app/'node_modules/@jackice/pi-tool-ui/dist/index.d.ts').is_file()
        report = {
            'tarball': tarball.name,
            'sha256': digest,
            'files': len(listing),
            'has_dist_index': True,
            'has_types': True,
            'installed_version': installed['version'],
            'dependency_pi_ui': installed['dependencies']['@jackice/pi-ui'],
            'installed_pi_ui': json.loads((app/'node_modules/@jackice/pi-ui/package.json').read_text())['version'],
            'image_import': image_imported.stdout.strip(),
            'typescript_consumer': True,
            'extension': installed['pi']['extensions'],
            'import': imported.stdout.strip(),
        }
        (ROOT/'docs/evidence/i08-package.json').write_text(json.dumps(annotate(report, []), ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(annotate(report, []), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
