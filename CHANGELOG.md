# 1.3.5

- Fix tool renderer lifecycle and host contract edge cases: add `invalidate()` to Hashline/Write grouped components, isolate native renderer failures across Diff/Read/Bash/Write fallback paths, and expire unmatched mouse press/click pairs.
- Bound retained inline-image state to 8 entries/states, release image budget slots on eviction, invalidate stale async image jobs across removal/replacement/reduction, and preserve Kitty delete instructions across refresh, eviction, cleanup and text-only transitions.
- Preserve settings file permissions during migration, create temporary files exclusively, and clean them up on write/rename failure.
- Require `@jackice/pi-ui@^0.11.6`; verified with Pi 1.9.1 and 199 unit tests.

# 1.3.4

- Pick up `@jackice/pi-ui@0.11.6`: diff cards draw only leading indentation as dim `→`/`·` and expand inline tabs to spaces, so tab-indented files no longer repeat bright arrows in the add/remove tone.

# 1.3.3

- Documentation release: publish the updated inline-image README (configuration, `Ctrl+O`, `/refresh-images`, JPEG conversion) in the npm tarball. No runtime code changes.

# 1.3.2

- Convert Pi's resized JPEG read images to PNG before the Kitty image budget, so large screenshots no longer render `[image unavailable]`.

# 1.3.1

- Read the outer terminal identity from the tmux server environment when the pane reports `TERM_PROGRAM=tmux`, so Ghostty/tmux no longer requires manually setting `TERM_PROGRAM`.

# 1.3.0

- Add opt-in inline image rendering for `read` on tmux: Kitty APC uploads, placement, Unicode placeholders, natural-size cell geometry, and targeted cleanup.
- Add `toolUi.images` configuration (`enabled`, `maxWidthCells`, `maxHeightCells`); default off.
- Add manual `/refresh-images` recovery for detach/reattach; automatic reattach is intentionally out of scope.
- Fail closed for no tmux, unknown outer terminals, native image protocols, hidden windows, multi-client sessions, and nested tmux.
- Add SIGTERM/session tree cleanup through the public TUI terminal write path.
- Requires `@jackice/pi-ui@^0.11.1`.

# 1.2.10

- Stop Bash renderer closures from retaining obsolete tool card components through the host render context.

# 1.2.9

- Animate the corner glyph on live OMP Bash cards by default. Set `toolUi.tools.bash.runningAnimation` to `false` to disable it; final and historical cards remain static.

# 1.2.7

- Use `@jackice/pi-ui ^0.10.0` so Pi installations keep one UI copy alongside Gate/Subagents.

# 1.2.6

- Card First is now enabled by default for OMP Write and Bash: the first visible Call is a real panel, missing `path`/`content`/`command` use a same-shape placeholder, status follows `argsComplete`/`executionStarted`, and no bare input frame is emitted. Set `cardFirst: false` to restore the previous first frame.
- Add `toolUi.tools.write.stableStreamingViewport` (default `true`, OMP only) and `streamingViewportRows` (default `12`, `2..100`): the streaming Write card grows monotonically, keeps the newest lines, and holds a fixed height after saturation; the summary row is inside the budget and the omission hint moves to the bottom border when `maxPreviewRows: 1`.
- Add opt-in `toolUi.tools.bash.stableStreamingViewport` (default `false`) and `streamingViewportRows` (default `12`): OMP Bash freezes the Output body height after saturation, keeps the newest rows, and counts the summary inside the budget; the command section, truncation notices, and final preview are unchanged.
- Follow the real content tail with four-digit streaming gutter numbers instead of previewing the file head; inputs above 1 MiB or 20,000 lines degrade explicitly.
- Release the active viewport on final success/error and ignore late partial results; a new args round no longer inherits stale prepared rows.
- Requires `@jackice/pi-ui@0.9.3`.

# 1.2.5

- Remove the outer vertical padding from Read and Write OMP cards. Adjacent Bash, Read, and Write OMP cards use one host separator row.
- Preserve horizontal inset, native image handling, and readable downstream fallback.

# 1.2.4

- Bash omp removes the two extra outer padding rows while preserving horizontal inset, card content, and the normal tool separator. Legacy and disabled Bash paths retain their existing layout.
- Bash renderer failures use the downstream renderer when available and keep a bounded diagnostic if it also fails.
- Pins pi-ui to 0.9.2 and declares host SDK packages as wildcard peers. Verified with Pi 1.7.0.

# 1.2.3

- Fix: omp Read keeps the Hashline source path in the frame header instead of only in the raw `[path#TAG]` body.

# 1.2.2

- Performance-only release: legacy paths return views directly, call patches are omp-only, and fallback components are created lazily.
- G5 performance evidence: startup/RSS, component first/hot/resize, hot PTY latency, and 1000-view heap pass for legacy and omp.
- No user-facing behavior changes.

# 1.2.1

- English README and release metadata for npm/GitHub consumers. No runtime changes.

# 1.2.0

- Added `toolUi.tools.{bash,read,write,edit,hashline}.layout`: defaults to `legacy`, accepts `omp`.
- `omp`: Bash hides the default title and renders command/output in one card with a footer status; Read puts the path plus requested/actual range in the header; Write puts the path and final line count in the header; Edit puts single-file path/stats in the header.
- Bash/Read/Write/Edit share a two-slot gate: the call is hidden in the same frame only after the result preflight succeeds; failures keep the call visible with a safe fallback.
- Requires `@jackice/pi-ui@0.9.0`.
- Verified with 72 unit tests and real Pi 1.6.0 PTY runs for Bash/Edit/Read/Write omp cards.

# 1.1.1

- Hashline Read 不再在卡片内重复路径；锚点原文已含路径。

# 1.1.0

- Read/Write 结果卡片直接显示路径，隐藏原生 call 行；Write 流式预览保留。
- 图片 Read 仍保留原生 call 以维持媒体路径。

# 1.0.0

- 完整 profile：Bash、Write、Read 与 Edit/Hashline Migration。
- G0–G7 与 T7-05 签署；性能预算通过；0.2.x preview 文档/许可勘误合并。

# 0.2.3 (preview erratum)

- 已发布 README 的 next 版本与 CHANGELOG 历史依赖修正。
- 发布产物增加 Hashline golden 验证。

# 0.2.2 (preview erratum)

- 已发布 README 携带已知限制（R2/R3、T7-02/T7-04、vendored ANSI）。
- 对齐 pi-ui 0.8.1 与发布证据。

# 0.2.1 (preview erratum)

- 修正 README/CHANGELOG 依赖与安装说明。
- 补充 LICENSE；随 pi-ui 0.8.1 发布 vendored ANSI 的 NOTICE。

# 0.2.0 (preview)

- Bash slot C：原生 shell/call，`BashView` 命令/输出/截断/全量路径。
- Write：流式参数预览、最终 `WriteView`、Pi 公开 `highlightCode` 有界高亮。
- Read：`ReadView` 行号/范围/截断、Hashline 原文、图片原生回退。
- G6 集成、安全栈、混合 pi-ui、headless/RPC、回滚演练通过；G7 发布待办。
- 依赖 `@jackice/pi-ui@0.8.0`。

# 0.1.0

- Migration profile：接管 `edit` 与 `hashline` 的结果 Diff，行为等价于 `hashline-diff` + `pi-ui@0.5.1`。
- 一次性映射 `editDiff.nativeEdit` 与 `PI_HASHLINE_DIFF` 到 `toolUi`。
- 默认全部关闭；关闭时返回下游 renderer。
