# Release 1.2.6 / pi-ui 0.9.3

Published to `next`, promoted to `latest`, and installed in the production extension tree. Production settings were not modified. Restart Pi or run a verified reload for the running session.

## Published

| Package | Version | Tag | Registry integrity |
|---|---|---|---|
| `@jackice/pi-ui` | 0.9.3 | `latest` + `next` | `sha512-3XeSRbWfIULc8TfhAD+vpvyhXPHuTxoooJsE7uKM4HnHCm0UBCxciAmwA9J/xpLtMbOrtwzcrghaAvBv234Wpg==` |
| `@jackice/pi-tool-ui` | 1.2.6 | `latest` + `next` | `sha512-jBvbgiMHkAUs0AnxKsTKUtwLtT8vmzFHzAszoT3lwEHqRkjIEdWrF2IN8Z9XCOpZPHcPHQw+03xRQdLB1xZYhA==` |

Registry install verification: `docs/evidence/released-1.2.6.json` (Pi 1.6.1, resolved 0.9.3/1.2.6, 8 visible frames, 0 bare).

## Artifacts

| Package | Version | Integrity |
|---|---|---|
| `@jackice/pi-ui` | 0.9.3 | `sha512-3XeSRbWfIULc8TfhAD+vpvyhXPHuTxoooJsE7uKM4HnHCm0UBCxciAmwA9J/xpLtMbOrtwzcrghaAvBv234Wpg==` |
| `@jackice/pi-tool-ui` | 1.2.6 | `sha512-jBvbgiMHkAUs0AnxKsTKUtwLtT8vmzFHzAszoT3lwEHqRkjIEdWrF2IN8Z9XCOpZPHcPHQw+03xRQdLB1xZYhA==` |

- `pi-tool-ui@1.2.6` depends on `@jackice/pi-ui@0.9.3`.
- Release evidence: `docs/evidence/release-1.2.6.json`.
- Defaults: Write/Bash `cardFirst=true`; Write `stableStreamingViewport=true`; Bash `stableStreamingViewport=false`.

## Publish order

Already executed for `latest`/`next` and the production extension tree. Restart/reload still required for running Pi sessions.

```bash
cd pi-ui
npm publish --tag next
npm view @jackice/pi-ui@0.9.3 dist.integrity

cd ../pi-tool-ui
npm ci
npm test
npm run typecheck
npm run lint
npm run build
npm publish --tag next
npm view @jackice/pi-tool-ui@1.2.6 dist.integrity
```

Expected integrity values are listed above. After publishing, verify the resolved dependency from a clean install:

```bash
npm install --legacy-peer-deps @jackice/pi-tool-ui@1.2.6
node -e "console.log(require('@jackice/pi-tool-ui/package.json').dependencies)"
```

## Production smoke

Executed on the installed production tree (isolated Agent dir, production `toolUi` settings): 8 visible frames, 0 bare, 0 non-card. Evidence: `docs/evidence/production-deploy-1.2.6.json`.

1. Backup: `~/.pi/agent/backups/tool-ui-1.2.6-20261201-171003`.
2. Installed `@jackice/pi-tool-ui@1.2.6` + `@jackice/pi-ui@0.9.3`; production `settings.json` unchanged.
3. Restart Pi or run a verified `/reload`; the current running session keeps the old module until then.

## Rollback

- Level 1: `toolUi.tools.write.cardFirst=false`, `toolUi.tools.bash.cardFirst=false`, `toolUi.tools.write.stableStreamingViewport=false`, `toolUi.tools.bash.stableStreamingViewport=false`.
- Level 2: restore `@jackice/pi-tool-ui@1.2.5` + `@jackice/pi-ui@0.9.2`, and remove the new fields from settings (the old strict parser rejects unknown keys).
- Keep the old tarballs until a production smoke passes.

## Known limits

- No npm publish, dist-tag promotion, or production switch has been executed.
- G4 idle memory is gated on private physical footprint (+1.45MiB); raw RSS median (+2.64MiB) is reported as informational because shared/file-backed pages dominate it.
