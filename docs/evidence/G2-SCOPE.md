# G2 Frozen Scope (2026-12-07)

Plan: `dotfiles/docs/pi-ui/pi-ui-tmux-image-implementation-plan-v2.0.md` §6.1.1.

Included in G2:

- real tmux 3.8 attached client read; 17x44 cell; natural-size
- bare APC upload/placement/placeholders
- regular-mode SIGTERM targeted delete
- manual `/refresh-images` detach/reattach
- I08 tarball, public types, dependency/import checks
- fail-closed for disabled images, no tmux, unknown outer terminal, native protocol, hidden/multi-client

Deferred to G3 (not PASS, not G2 blockers):

- real nested tmux server
- fullscreen SIGTERM and full session/tree/reload cleanup
- isolated-budget 32 exhaustion/recovery
- full real visual matrix

Out of all planned scope: automatic detach/reattach. Only manual `/refresh-images` is supported.
