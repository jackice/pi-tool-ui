# Release 1.3.2

- Date: 2026-12-08
- Repository: `github.com/jackice/pi-tool-ui`
- Commit: `24a83c4`
- npm: `@jackice/pi-tool-ui@1.3.2`
- Release/code commit: `24a83c4`
- Docs/waiver commit: `455835e`
- Docs alignment commit: `0f60607`
- Tag: `v1.3.2` at `24a83c4`; docs tag `v1.3.2-docs` at `455835e`
- Dependency: `@jackice/pi-ui@^0.11.1` (published 0.11.1)
- Tarball: `jackice-pi-tool-ui-1.3.2.tgz`
- Tarball SHA-256: `942eea59877d5b4a304cfb90d41d11abc9a2c045e001ae067e60b58a98938f1a`

## Verification

- pi-tool-ui: 24 files / 177 tests; typecheck and build pass.
- I08: build, pack, clean temporary install, no `NODE_PATH`, default import, `@jackice/pi-ui/image` import, TypeScript consumer, installed pi-ui 0.11.1.
- Real tmux: natural-size read, 17x44 cell, SIGTERM regular/fullscreen, `/tree`, session switch, manual `/refresh-images`, nested tmux, isolated budget.
- Large-image fix: Pi-resized JPEG is converted back to PNG before the Kitty budget; user confirmed the 2546x1248 screenshot displays after restart.

## Scope and limitations

- tmux-only inline image host; automatic detach/reattach is out of planned scope; use `/refresh-images`.
- Image results remain collapsed by default; press `Ctrl+O` to expand.
- Full G3 visual matrix is waived per `docs/evidence/g3-visual-waiver.md`; G0-C supplies the full prototype visual coverage.

## Packaging note

The npm 1.3.2 tarball is built from `24a83c4`; its README predates the inline-image documentation. The authoritative README and release/waiver records are on `main`/`v1.3.2-docs`. No code differs between the release and docs tags.

## Rollback

- Install the previous package explicitly: `pi install npm:@jackice/pi-tool-ui@1.3.1`.
- Disable inline images by setting `toolUi.images.enabled=false` or removing the `toolUi.images` block; restart Pi.
- If a visual regression is found, reopen G3 and restore the previous tarball until the next patch.
