# Release 1.3.5

- Date: 2026-12-30
- Repository: `github.com/jackice/pi-tool-ui`
- Commit: tag `v1.3.5`
- npm: `@jackice/pi-tool-ui@1.3.5`
- Dependency: `@jackice/pi-ui@^0.11.6`
- Tarball SHA-256: `312d9c95af1944c27410f736874b63e3a89ede7a6cf8c5c30cf241a5f75c26ed`
- Changes: component host-contract hardening, bounded image state lifecycle, unified native renderer fallback isolation, safer settings migration, and mouse click dedup expiry.

## Verification

- `npm run typecheck`, `npm run lint`, `npm test` (27 files / 199 tests), `npm run build`
- Real tmux 3.8a + Pi 1.9.1 image lifecycle probes: read image, config matrix, `/refresh-images`, real attached-client read, detach/reattach refresh, SIGTERM regular and fullscreen targeted delete.

## Rollback

- Install `@jackice/pi-tool-ui@1.3.4`; restore the previous production settings backup if needed.
