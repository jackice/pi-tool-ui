# 1.2.0

- 新增 `toolUi.tools.{bash,read,write,edit,hashline}.layout`：缺省 `legacy`，可选 `omp`。
- `omp`：Bash 无默认标题、命令/输出同框、底部状态；Read 路径/requested 或 actualRange 入顶边；Write 路径/final 行数入顶边；Edit 单文件路径/统计入顶边。
- Bash/Read/Write/Edit 使用共享双 slot gate：result 准备成功后同帧隐藏 call；准备失败保留可见 call 与安全回退。
- 依赖 `@jackice/pi-ui@0.9.0`。
- 验证：72 单测；真实 Pi 1.6.0 PTY 覆盖 Bash/Edit/Read/Write omp 单卡片。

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
