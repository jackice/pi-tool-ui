# G3 Visual Acceptance Record

- Date: 2026-12-08
- Candidate: `@jackice/pi-tool-ui@1.3.2`
- Repo commit: `24a83c4`
- Host: official Pi 1.8.0, tmux 3.8, Ghostty 1.4.0
- User confirmation: after restarting Pi with 1.3.2, a real 2546x1248 PNG screenshot read through `read` displayed as an image instead of `[image unavailable]`.
- Screenshot under test: `Screenshot 2026-12-08 at 10-39-56.png` (PNG, 2546x1248, Pi resized it to JPEG; 1.3.2 converts it back to PNG).

## Accepted evidence

- G0-C: full real Ghostty/tmux visual matrix for the prototype path (regular/fullscreen, two panes, color, orientation, collapse/reopen, overlay, residual checks).
- G2/G3 byte and lifecycle evidence for the final extension: real tmux read, natural-size geometry, SIGTERM, `/tree`, session switch, manual `/refresh-images`, nested tmux, isolated budget, I08.

## Waived scope

The full G3 visual matrix is not repeated for the final extension. This waiver is limited to repeated visual rounds and multi-pane screenshots; it is not a claim that G0-C screenshots are final-package evidence.

Reason: the final extension has real byte-level and lifecycle evidence; the user has confirmed the final package displays the problematic large screenshot after the JPEG-to-PNG fix. Any visual regression found in normal use should reopen G3.
