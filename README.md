# @jackice/pi-tool-ui

Tool result cards for Pi. Native execution, permissions, and tool schemas are preserved; only presentation changes. `edit`/`hashline` use the migration profile, while Bash/Write/Read are independent previews.

## Status

- All tools are disabled by default; a fresh install does not change native behavior.
- Existing `editDiff.nativeEdit` or `PI_HASHLINE_DIFF` settings are migrated automatically. Otherwise run `/tool-ui-migrate` to preview/apply the migration. See [docs/migration.md](docs/migration.md).
- Bash, Write, and Read passed their G0/G2/G3/G4/G5 and G6 integration reviews. They remain opt-in.

## Known limitations

- Dist-tags: `latest=1.1.1`; `1.2.1` is available on `next`. `0.1.0` is the legacy migration release.
- Approval Gate inherits R2/R3 (High/Open; see `pi-approval-gate/docs/security-review.md`). This package does not widen its scope.
- The ANSI helpers in `pi-ui` are vendored from pi-tui 1.6.0; re-sync the oracle when upgrading pi-tui. The `approval` subpath still requires the host pi-tui.
- T7-02 covers 20 cold starts/RSS and 100/1000/10000-line rendering. It does not cover 1000 partial updates or 1000 historical tool rows.
- T7-04 covers rollback for Bash/Write/Read. Reverting Edit/Hashline migrations requires opting back into the legacy extension.

## Install

```bash
pi install npm:@jackice/pi-tool-ui
```

Requires `@jackice/pi-ui@0.9.0`. Pi provides `@earendil-works/pi-coding-agent` and `@earendil-works/pi-tui`; do not install a second Pi runtime.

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
```
