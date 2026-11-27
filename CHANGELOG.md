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
