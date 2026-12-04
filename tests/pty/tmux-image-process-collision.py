#!/usr/bin/env python3
"""Audit deterministic Kitty ID collisions between Pi processes in one pane."""

import argparse
import json
from pathlib import Path
import subprocess


PNG = "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAIklEQVR4nGP4z8CAFWEXxYNGNVCkAZfM//8MWNGoBppoAACmXD7QX2VllQAAAABJRU5ErkJggg=="


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prototype", required=True, type=Path)
    parser.add_argument("--seed", type=lambda value: int(value, 0), help="force the same test seed in both processes")
    options = parser.parse_args()
    prototype = options.prototype.resolve()
    source_resolver = prototype / "packages/coding-agent/src/experimental/source-resolver.ts"
    frame_module = (prototype / "packages/tui/src/tmux-image-frame.ts").as_uri()
    program = f'''
        import {{ TmuxImageFrame }} from {json.dumps(frame_module)};
        const frame = TmuxImageFrame.forPane("%0", undefined, {options.seed if options.seed is not None else 'undefined'});
        const preview = frame.create({json.dumps(PNG)}, 4);
        const writes = [];
        frame.beforeFrame(preview.render(4), (data) => writes.push(data));
        const upload = writes.join("").match(/a=t,f=100,i=(\\d+),/);
        if (!upload) throw new Error("first Kitty upload was not emitted");
        process.stdout.write(upload[1] + "\\n");
    '''
    command = [
        "node", "--import", str(source_resolver), "--input-type=module", "-e", program,
    ]
    ids = [int(subprocess.check_output(command, text=True).strip()) for _ in range(2)]
    result = {
        "host": "Pi TUI source prototype, two fresh Node processes",
        "pane": "%0",
        "image_ids": ids,
        "collision": ids[0] == ids[1],
        "seed_mode": "forced test seed" if options.seed is not None else "independent random seeds",
        "scope_limit": "Reports ID allocation only; does not send uploads to Ghostty or inspect terminal pixels.",
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
