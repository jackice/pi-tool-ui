# Release 1.3.3

- Date: 2026-12-08
- Repository: `github.com/jackice/pi-tool-ui`
- Commit: tag `v1.3.3`
- npm: `@jackice/pi-tool-ui@1.3.3`
- Dependency: `@jackice/pi-ui@^0.11.1`
- Tarball SHA-256: `dc89311a274a5dd56fa6c590f8d7c6d21da49447017948260dbcc16adb4f9f0e`
- Changes: documentation only; the npm tarball now includes the inline-image README. No runtime code changes from 1.3.2.

## Verification

- pi-tool-ui tests/typecheck/build
- I08 build, pack, temporary install, public types, image subpath import
- README in tarball contains inline images/config/JPEG notes

## Rollback

Install `@jackice/pi-tool-ui@1.3.2`; runtime behavior is identical.
