# @jackice/pi-tool-ui

Tool result cards for Pi. Native execution, permissions, and tool schemas are preserved; only presentation changes. `edit`/`hashline` use the migration profile, while Bash/Write/Read are independent previews.

## Status

- All tools are disabled by default; a fresh install does not change native behavior.
- Existing `editDiff.nativeEdit` or `PI_HASHLINE_DIFF` settings are migrated automatically. Otherwise run `/tool-ui-migrate` to preview/apply the migration. See [docs/migration.md](docs/migration.md).
- Bash, Write, and Read passed their G0/G2/G3/G4/G5 and G6 integration reviews. They remain opt-in.

## Known limitations

- `0.1.0` is the legacy migration release.
- Approval Gate inherits R2/R3 (High/Open; see `pi-approval-gate/docs/security-review.md`). This package does not widen its scope.
- The ANSI helpers in `pi-ui` are vendored from pi-tui 1.6.0 and checked against the Pi TUI test oracle.
- T7-02 covers 20 cold starts/RSS and 100/1000/10000-line rendering. It does not cover 1000 partial updates or 1000 historical tool rows.
- T7-04 covers rollback for Bash/Write/Read. Reverting Edit/Hashline migrations requires opting back into the legacy extension.

## Install

```bash
pi install npm:@jackice/pi-tool-ui
```

Depends on `@jackice/pi-ui@^0.11.1`. Verified with Pi 1.8.0. Pi provides `@earendil-works/pi-coding-agent` and `@earendil-works/pi-tui`; do not install a second Pi runtime.

## Configuration

```json
{
  "toolUi": {
    "enabled": true,
    "tools": {
      "edit": { "enabled": true },
      "hashline": { "enabled": true },
      "bash": { "enabled": true },
      "write": { "enabled": true },
      "read": { "enabled": true }
    }
  }
}
```

`toolUi.enabled` is the master switch. Configuration is read at startup; restart or `/reload` after changes.

## Inline images

Inline images are opt-in and tmux-only:

```json
{
  "terminal": {
    "showImages": true,
    "images": "auto"
  },
  "toolUi": {
    "enabled": true,
    "tools": {
      "read": { "enabled": true }
    },
    "images": {
      "enabled": true,
      "maxWidthCells": 60,
      "maxHeightCells": 20
    }
  }
}
```

- `terminal.images` must be `auto`; `kitty`/`iterm2`/`false` hand control back to Pi or disable images.
- `tmux set-option -g allow-passthrough on` is required.
- Use `Ctrl+O` to expand an image result. Use `/refresh-images` after detach/reattach or terminal changes.
- The host fails closed for non-tmux, unknown/nested terminals, hidden windows, and insecure multi-client sessions. Automatic reattach is intentionally out of scope.
- Pi may resize large screenshots to JPEG; 1.3.2 converts them back to PNG before upload.

Optional OMP-style layout (defaults to `legacy`):

```json
{
  "toolUi": {
    "tools": {
      "bash": { "enabled": true, "layout": "omp" },
      "read": { "enabled": true, "layout": "omp" },
      "write": { "enabled": true, "layout": "omp" },
      "edit": { "enabled": true, "layout": "omp" }
    }
  }
}
```

### Stable Write streaming viewport

With `layout: "omp"`, Write keeps a fixed-height streaming card until the tool finishes:

```json
{
  "toolUi": {
    "tools": {
      "write": {
        "enabled": true,
        "layout": "omp",
        "stableStreamingViewport": true,
        "streamingViewportRows": 12
      }
    }
  }
}
```

- `stableStreamingViewport` (default `true`, OMP only): the card grows with the stream, never shrinks while content changes, and stops growing at the row budget. It always shows the newest content instead of the file head.
- `streamingViewportRows` (integer `2..100`, default `12`): body rows including the summary row. Effective capacity is `min(streamingViewportRows, maxPreviewRows)`. With `maxPreviewRows: 1`, the card keeps one newest row and moves the omission hint into the bottom border.
- The summary row is counted inside the budget; blank padding stays above the newest rows. On final success the card switches once to the existing compact head preview. Errors keep native diagnostics.
- Set `stableStreamingViewport: false` to restore the previous preview layout without changing any other option.
- Requires `@jackice/pi-ui@0.9.3`, which exports `WriteView#viewportDraft`. With older pi-ui the option stays inert and the previous preview is rendered.

### Stable Bash output viewport (opt-in)

Bash can use the same Tail viewport for OMP output. It is off by default:

```json
{
  "toolUi": {
    "tools": {
      "bash": {
        "enabled": true,
        "layout": "omp",
        "stableStreamingViewport": true,
        "streamingViewportRows": 12
      }
    }
  }
}
```

- Only the Output body is stabilised, after the first non-empty partial. The command section, truncation notices, full-output path and footer keep their existing rules, so the total card height can still change when those appear.
- Capacity is `min(streamingViewportRows, output.previewRows)` and includes the summary row.
- Final success/error and expanded mode keep the existing preview. Set the option to `false` (default) for no change.

### Bash running corner

Running OMP Bash cards animate the corner dot by default. Set `toolUi.tools.bash.runningAnimation` to `false` and reload to restore the static dot, or use `"ascii"` for `| / - \`. Pending, completed, historical, legacy, and native fallback cards do not animate. Older UI packages without the Bash footer cache keep the static dot.

### Card First (Write/Bash, OMP)

Card First is enabled by default for OMP Write and Bash in this release:

```json
{
  "toolUi": {
    "tools": {
      "write": { "enabled": true, "layout": "omp", "cardFirst": true },
      "bash": { "enabled": true, "layout": "omp", "cardFirst": true }
    }
  }
}
```

- When enabled, the first visible OMP Call is already a real `WriteView`/`BashView` panel: missing `path`/`content` or `command` use a same-shape compact placeholder; no bare text, path, or command frame.
- Status follows public `argsComplete`/`executionStarted`: streaming → pending → running; final success/error still comes only from the real result.
- `cardFirst` is independent of `stableStreamingViewport`: either can be toggled alone. Defaults: `cardFirst` on for both tools, Write viewport on, Bash viewport off.
- Turn it off with `cardFirst: false` to restore the previous first-frame strategy without changing the viewport. Legacy layout ignores the option.

## Migrating from hashline-diff

- `editDiff.nativeEdit === true` → `tools.edit.enabled`
- `PI_HASHLINE_DIFF !== "0"` → `tools.hashline.enabled` (unset counts as enabled)
- Logical OR of both → `toolUi.enabled`
- Existing `toolUi` wins and conflicts with legacy values are reported

Back up `~/.pi/agent/settings.json` and the legacy extension directory before migrating. Do not load the legacy `hashline-diff` in the same process.

## Development

```bash
npm install --legacy-peer-deps
npm test
npm run typecheck
npm run build
uv run --with pyte python tests/pty/migration-parity.py
npm run test:viewport
npm run test:pty:viewport
npm run test:pty:bash
npm run test:pty:equivalence
npm run test:pty:startup
npm run test:pty:package
npm run test:card-first
npm run test:pty:card-first
npm run test:pty:card-first:export
npm run test:pty:card-first:regression
npm run test:pty:card-first:compressor
npm run test:pty:card-first:bash-cases
npm run test:pty:release
npm run bench:card-first
npm run bench:viewport
npm run bench:viewport:heap
```
