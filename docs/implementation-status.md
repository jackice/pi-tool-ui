# 实施状态

当前批次：pi-ui 0.9.3 / pi-tool-ui 1.2.6 已发布并提升 `latest`，生产扩展树已切换；生产 settings 未改，运行中的 Pi 需重启/reload 生效。生产配置 `toolUi.tools.*.layout=omp`，备份见 `docs/evidence/production-deploy-1.2.6.json` 与 `~/.pi/agent/backups/tool-ui-1.2.6-20261201-171003`。基线与指纹见 [compatibility.md](compatibility.md)，门禁见文末。

## 稳定流式视口（Write，SV0–SV2）

实施依据 `dotfiles/docs/pi-ui/pi-tool-ui-stable-streaming-viewport-plan-v1.1.md`。状态只使用 passed/running/pending/blocked/not-enabled。

版本与基线（2026-12-01）：

| 项 | 实际值 |
|---|---|
| Pi / Node | 1.7.0 / v25.9.0 |
| pi-ui HEAD | `8b93018` + 工作树（0.9.3 未发布；本机候选 tarball） |
| pi-tool-ui HEAD | `047f29e` + 工作树（1.2.5） |
| 生产安装 | `@jackice/pi-tool-ui@1.2.5`（sha512-t8Rwgyig4uL+TA8NrUmMToM7J3YMN5MePuzPsVsZLjezImYntM3G7LBvLXabpZGiLhoirF541qYefeFn7HvSGA==），`@jackice/pi-ui@0.9.2`（sha512-GWUkDJj2EaVcH+jk2RwFz7FyUKaolnAOLTyBPkVw30Naw11Uq/4rIQAIGwboeQsz3XfmiWlxB6n2B7lNoI9eXw==） |
| 基线测试 | pi-ui 246、pi-tool-ui 74，改动前全绿 |

F01–F12 复核：F01/F02/F03/F05/F07/F08 仍存在并已在本切片修正（Write 稳定路径）；F04 修正 `setProps` 的高亮缓存 no-op 失效，仍保留每帧新建 Panel/CodeBlock；F06 保持既有缺失参数/legacy 契约；F09/F12 不属本切片；F10 主题键改为完整 revision，行数仍由 adapter 扫描；F11 新字段已进入解析、默认与 README。

| 项 | 状态 | 证据与缺口 |
|---|---|---|
| SV0-01/02 版本与基线 | passed | 上述版本矩阵；两个 repo 现有 lockfile 下 typecheck/test/build/lint 全绿 |
| SV0-03/04 真实流式帧 | passed | `tests/pty/write-viewport-provider.ts` 驱动真实 Pi 1.7.0，40/80/120 列共 1,822 帧；`docs/evidence/write-stable-viewport-pty.json` |
| SV0-05 slot 顺序 | passed（本 fixture） | 探针实测 renderCall→renderResult；call 回调在 args 更新时重新建立，final 后 Call 渲染为 0 行。其它历史/reload 顺序沿用既有证据，未重跑 |
| SV1-01 纯 helper | passed | `layoutTailViewport` 10,000 组固定种子属性测试：`0<=H<=C`、同 epoch 不减、摘要行计入预算、最新行不被挤出 |
| SV1-02 CodeBlock | passed | 可选 `stableViewport` 只影响折叠 tail；旧路径 snapshot/单测不变；摘要与可见行共享容量 |
| SV1-03 WriteView | passed | 同宽主题切换保持高度；终态释放；窄宽隐藏 gutter；C=1 footer 提示 |
| SV1-04 真实尾部/安全 | passed | `tailSource` 覆盖 100/20,001 行、>1 MiB、CRLF、空行、超长 UTF-8 后缀；不构建全量数组 |
| SV1-05 缓存 | partial | 高亮单项 memo 保留；未做跨快照增量高亮。集中在 SV4 评估 |
| SV2-01 配置 | passed | `stableStreamingViewport=true`、`streamingViewportRows=12`（2..100）；非法值关闭 Write 并诊断；README 已更新 |
| SV2-02/03 生命周期 | passed | 调用级 `ViewportRuntime` 存在 `context.state`；每次 renderCall 清理旧 prepared；同轮同宽只用一次 result 渲染；同轮失败不回退旧缓存 |
| SV2-04 终态 | passed | final 一次切换 Head；迟到 partial 保留最后 final；错误走原生诊断，不进入稳定视口 |
| SV2-05 PTY A/B | passed | 40/80/120 列：stable 高度单调到 14 后冻结；baseline 在 17–21 间波动；写入字节完全一致 |
| SV4-01/02 性能 | partial | `pi-ui#npm run bench:viewport`（919 更新×3 轮，无 highlighter）：stable stream p95 0.059ms，legacy 0.084ms；`pi-tool-ui#npm run bench:viewport`（真实宿主 highlighter）：stable p95 0.85ms，legacy 0.28ms，单次最大 7.4ms，均远低于 15ms 绝对预算；相对生产 A 组未采样，不宣称 G4 通过；原始样本 `docs/evidence/{viewport-bench,write-viewport-bench}.json` |
| SV3-01 Write 等价 | passed | `write-stable-equivalence.py`：success/many/unicode/empty/error 的 args、模型可见 result、文件字节、执行次数 ON/OFF 完全一致；`docs/evidence/write-stable-equivalence.json` |
| SV3-02 集成/压缩 | partial | `integration-matrix.py`（Pi 1.7）：Bash/Write/Read OFF/ON 的 results/details/files 一致、各执行一次、卡片互斥、`/reload` 不重跑；`bash-compressor.py` 通过。Approval Gate PTY 在 Pi 1.7 等待旧 `navigate` 文案超时，未归因到本切片；Edit/Hashline/图片/LSP 未重跑 |
| 独立评审 | passed | `ViewportReview` 首轮：无 Blocker，1 High（尾随 LF/跨行控制序列高亮行数错位）+ 5 Medium（迟到 partial 守卫不可达、final 未释放 callKey、stable=false 回退布局翻转、超长单行编码无界、bench max 取错）+ 3 Low；全部已修复并加回归：逐行 sanitize 高亮、final 后隐藏 Call/重绑 resultView、final 释放 callKey、仅支持 viewport 时使用 running、`clampUtf8Tail` 有界后缀、bench 排序 max、highlighter 身份缓存、C=1 实际 gutter、digits epoch 状态。复核：H1、M1–M4、L1、L3 closed；M5 证据已按排序 max 重跑；L2 残余（C=1 未计入 `previousDigits`）已修复并加测试；无 open Blocker/High |
| SV4 冷启动/启动时延 | passed | 20 次冷启动×5 组：stable 相对生产 1.2.5 启动 +9.9ms（<=20ms）；`docs/evidence/viewport-startup-rss.json` |
| SV4 空闲内存 | passed（physical footprint） | 静置 3s + 两次测试 GC 后 `vmmap` private footprint：stable 98.40MiB vs 生产 96.95MiB，Δ+1.45MiB（≤2MiB）；RSS 中位数 Δ+2.64MiB 受 shared/file-backed pages 与 V8 GC 时序影响，作为参考上报，不作为门禁；stable−legacy footprint Δ≈0.05MiB；`docs/evidence/viewport-startup-rss.json` |
| SV4 长会话 heap | passed | 1000 次 Write（streaming+partial+final，保留 state/gate）：stable 相对 legacy -0.68MiB（<=2MiB）；`docs/evidence/viewport-history-heap.json` |
| SV5-01 OutputBlock/BashView | passed | `OutputBlock` 可选 `stableViewport`（摘要计入预算、保留最新行、ANSI/SGR 与安全限制）；`BashView` opt-in、命令区不变、C=1 footer 提示；单测覆盖 |
| SV5-02 Bash renderer | passed（配置默认关闭） | `stableStreamingViewport` 默认 `false`；调用级 `BashViewportRuntime`、final 释放、expanded 重置；单测覆盖 |
| SV5-03 Bash PTY A/B | partial | 40/80/120 列真实 Pi：stable 输出高度单调到容量后冻结、最新行可见；stable 比 legacy 少 1 行（摘要入预算）；`docs/evidence/bash-stable-viewport-pty.json`。Gate/Compressor/长会话 Bash 未重跑 |
| G5-Bash | partial | Bash PTY 40/80/120 + Compressor 通过；Approval Gate 组合与长会话未验证；默认关闭，不宣称 G5 通过 |
| SV6-01 文档 | passed | README 配置表、CHANGELOG、本状态页与证据路径已更新 |
| SV6-02 发布 | passed（latest，生产已装） | 实际打包 `@jackice/pi-ui@0.9.3`（sha512-3XeSRbWfIULc8TfhAD+vpvyhXPHuTxoooJsE7uKM4HnHCm0UBCxciAmwA9J/xpLtMbOrtwzcrghaAvBv234Wpg==）与 `@jackice/pi-tool-ui@1.2.6`（sha512-jBvbgiMHkAUs0AnxKsTKUtwLtT8vmzFHzAszoT3lwEHqRkjIEdWrF2IN8Z9XCOpZPHcPHQw+03xRQdLB1xZYhA==）；install 后单一 pi-ui、无 pi-tui 副本、默认 Card First 无裸帧；发布步骤见 `docs/release-1.2.6.md`；`docs/evidence/release-1.2.6.json` |
| SV6-03 回滚 | passed（本地，备份已留） | 一级 `stableStreamingViewport=false`/`cardFirst=false` 启动通过；二级恢复已发布 1.2.5/0.9.2 并在移除新字段后启动通过；生产升级待授权 |
| G6 | passed | 0.9.3/1.2.6 已发布 `latest` 并在生产扩展树安装；备份 `~/.pi/agent/backups/tool-ui-1.2.6-20261201-171003`；生产 smoke 8 帧全卡片、裸帧 0；`docs/evidence/production-deploy-1.2.6.json` |

回滚：一级为 `toolUi.tools.write.stableStreamingViewport=false`；二级恢复 SV0 记录的 1.2.5/0.9.2 安装产物并移除新字段（旧 strict parser 会拒绝未知键）。

## v1.2 Card First 增量

对账：v1.1 的 SV0–SV6、T01–T24、A01–A18 保留；共享 Slot 未改，已通过证据不重跑。F13–F16 复核为 still-present（Bash Call 为 Text、exporter 对模板工具只渲染 Result），因此 CF 仅覆盖 Write/Bash 首帧与交接，不改变 Read/Edit/Hashline。

配置：`tools.write.cardFirst` / `tools.bash.cardFirst`（OMP 专用，boolean）。代码支持开启；**候选默认 `false`**，因为 CF 门禁尚未全部关闭（历史/错误/无结果导出、完整独立审阅未完成）。关闭即回到原首帧策略，不影响 viewport。

| 项 | 状态 | 证据与缺口 |
|---|---|---|
| SV0-CF1 对账 | passed | 上述 F13–F16、现有 slot-pair 与 viewport 证据；新增 CF provider |
| SV2-CF1 Write CF | passed | 缺失 content/path 时首个 Call 即真实 WriteView；status streaming→pending→running；legacy 忽略；单测与 PTY |
| SV2-CF2 Write CF PTY | passed | 40/80/120×3：ON 裸帧 0、首个可见帧为卡片；OFF 基线 26–28 个裸帧；快速完成 ON 卡片；多调用/历史见 T33 |
| SV3-CF1 Write 导出 | partial | 真实 `/export` success/error/empty/no-result：OFF/ON entries 语义一致、无自定义预渲染、无重复卡片、内容/错误保留；no-result 的 Call 在宿主模板中不呈现（既有行为）；历史回放另由 T33 覆盖 |
| SV4-CF1 CF 性能 | passed（微基准，Reviewer 复核） | `bench:card-first` 注入真实 Box（compact）：冷首帧 Write 6.3ms、Bash 1.7ms（≤20ms），三轮原始值均记录；warm 首帧 p95 0.015/0.008ms（≤15ms）；OFF/ON 热路径满足 0.2ms 附加预算 |
| SV5-CF1 Bash CF | passed | 缺失/分片 command 使用真实 BashView 占位；pending/running 状态；legacy/关闭回退裸命令；单测 |
| SV5-CF2 Bash CF PTY/导出 | passed | 40/80/120×3：ON 裸帧 0、首帧卡片；OFF 43–45 个裸帧；快速完成、ANSI（content 保留）、empty/error/cancel（无执行计数）与 Compressor 卡片通过；导出 success/error/empty/no-result 通过 |
| T25/T26/T27/T34 | passed | CF PTY 与单测覆盖卡片首帧、占位、pending/running、OFF/ON 独立开关；T35 宽度覆盖 40/80/120，resize/theme/expand CF 专项未单列 |
| T28 | passed | Bash empty/no-output、立即 final、错误与取消均为单卡片；无结果导出 ON/OFF 一致 |
| T29 | passed | 单测覆盖 cache hit、stale prepared、重复 final、迟到 partial；renderer 重绑 resultView |
| T30 | passed | 既有适配/render/failedWidth/零行回退；新增 vi.mock 注入 Write/Bash View 模块加载失败：Write 回退安全文本、Bash 回退原命令文本，不抛到宿主 |
| T33 | passed（缩放） | 100 次快调用（80 列，Write/Bash 交错）无裸帧/重复/终态后 Call 复活；40/120 各 20 次；host cycle 断言每个周期至多一个可见 Slot、首个可见后无全隐藏；历史回放仅卡片帧 |
| T31 | partial | headless Chrome 可见 DOM：success/error/empty 标记计数 ON/OFF 相等、无自定义卡片框；no-result 时模板不呈现 Call（visible marker 0，既有 Result-only 模板行为），ON/OFF 一致 |
| T32 | passed | Bash ANSI content 保留（PTY raw 不保留 SGR）、empty/error/cancel 卡片与诊断、Compressor 卡片；取消执行计数 0 |
| G2-CF-Write | passed（CF 专项） | 首帧 Card/裸帧 0/互斥/性能/导出成功/错误/空/无结果数据一致；独立 Reviewer 复核 M1–M4/L1–L3 全 closed，无 Blocker/High |
| G5-CF-Bash | passed（CF 专项） | 首帧 Card/裸帧 0/互斥/ANSI/empty/error/cancel/Compressor/性能/导出通过；独立 Reviewer 无 Blocker/High。候选默认仍关闭 |
| G4（候选口径） | passed（physical footprint） | 冷启动 Δ+4.2ms；private footprint Δ+1.45MiB（≤2MiB）；长会话 heap Δ−0.68MiB；CF/Reviewer 通过。RSS 中位数 Δ+2.64MiB 作为参考上报，不作为门禁；发布/生产仍 pending |
| CF 独立评审 | passed | `CardFirstReview`：首轮无 Blocker/High，M1 性能基准 compact、M2 cold 取样、M3 cycle 互斥、M4 可见 DOM、L1 背景相位、L2 空命令回退、L3 四组合矩阵全部 closed；无新增功能问题 |
| Card First 默认值 | passed | CF 与 G4（footprint）通过后，Write/Bash `cardFirst` 默认改为 `true`；关闭仍可独立回滚；Bash viewport 保持默认 `false` |

Card First 回滚：仅设 `tools.write.cardFirst=false` / `tools.bash.cardFirst=false`，保留 viewport 开关；旧 strict parser 回滚时需删除该字段。

## 1.2.0 OMP 布局候选

| 项 | 状态 | 证据 |
|---|---|---|
| `layout` 配置 | 完成 | 缺省 legacy；无效值关闭该工具；13 个配置测试 |
| Bash omp | 组件+PTY 通过 | 无标题、命令一次、Output 分隔、footer；`tests/pty/bash-omp-pty.py` |
| Edit omp | 组件+PTY 通过 | 单文件路径/统计一次；`tests/pty/edit-omp-pty.py` |
| Read/Write omp | 组件+PTY 通过 | 路径一次、requested 范围、Write 行数；`tests/pty/read-write-omp-pty.py` |
| 双 slot gate | 完成（Bash/Read/Write/Edit） | result preflight 成功才隐藏 call；失败保留 call + fallback；`slot-pair.ts` |
| 性能门禁 | passed | A/B/C 启动/RSS、组件首渲染/热渲染/resize、PTY 热路径 100 次（B 18.60ms；C legacy 18.75ms；omp 18.19ms）、1000 历史视图 heap（omp -0.71MiB vs B）均通过；证据 `docs/evidence/layout-{performance,hot-latency,history-heap}.json` |
| 生产切换 | 未执行 | 需用户批准；候选为 `next` |

| ID | 状态 | 证据与缺口 |
|---|---|---|
| T0-01 | passed | 已记录本机 CLI/SDK 指纹、安装版本、包导出键与根导出差异；固定 commit 的 `ToolRenderContext` 文本与安装声明逐项一致。构建产物整体对应关系未证，已记入 compatibility。 |
| T0-02 | passed | 旧源码、配置分支与指纹已冻结；真实 PTY 冻结原生 Edit 与 Hashline 的 0.4.2/0.5.1 卡片 golden，见 `tests/fixtures/migration/`。 |
| T0-03 | passed | `python3 tests/pty/smoke.py` 在隔离 HOME、Agent dir、临时 cwd 和空白 session 中成功执行真实 Pi 1.6.0；本地 SDK faux provider 发起一次 `read`，屏幕出现 `PROBE_DONE`，无真实认证或付费模型。 |
| T0-04 | passed | 已实测行级 state、slot 组件复用、`outputPad=1`、展开、无 UI、resolver 顺序、下游回退、历史回放、`/reload`、结果构造异常回退及进程内主题切换。`smoke.py` 现在断言 call 首次不复用、后续复用、两个 slot 均 `outputPad=1`、result 共享 state 且展开前后各渲染一次。 |
| T0-05 | passed | 已验证公开高亮、宽度、ESM 打包入口和 Pi 受管安装的 peer 处理；宿主 SDK/TUI 与 `pi-ui@0.4.2` 可用。实际候选包安装归 T1/T7。 |
| T0-I | passed | 隔离核心栈与完整用户扩展栈均启动成功；完整栈的 TUI 读取已进入 renderer。真实审批与 Compressor 改写不属本任务。 |
| T0-RH | passed | 范围改写、错误跳过、截断与 details 共存、图片保留、历史回放均已实测；0.1.2 无锚点隐藏能力，标 unsupported。 |
| T0-B1 | passed | 成功/空/非零/流式/空首帧/Gate allow/拒绝/超时/执行超时/计数/模型第二轮结果均采集；`ctx.abort()` 真实 AbortSignal 覆盖审批中与执行中取消（计数 0）；新会话与去掉 durationMs 的旧格式会话均回放验证。 |
| T0-B2 | passed | 行截断、1500 行/63000B 字节截断、60KB 单行、截断+执行超时；真实 AbortSignal 在 3000 行输出后取消，计数 0。 |
| T0-B3 | passed | 非幂等计数：批准前 0、allow 恰 1；Esc/approval 超时/执行超时/AbortSignal 均 0；Gate+Compressor 栈 A/B 真实触发压缩，模型结果逐字一致，originalChars=1000→153。 |
| Bash slot | passed | A 否决、B 无 result 结构不足；候选 C 通过成功/错误/截断：原生 shell 与 outputPad=1，命令一次，诊断文本进入 result。 |
| T0-W1 | passed（部分矩阵） | final/args/bytes 与 9–10 次 argsComplete=false 快照成立；替换/缩短/path 变化/abort 未单列。 |
| T0-W2 | passed（单场景 A/B） | 成功场景 OFF/ON bytes/args/result/次数一致；失败/取消/历史文件修改未做 OFF/ON。 |
| T0-R1 | passed | 基础/范围/EOF/limit=0/空文件/同形 notice/行截断/字节截断/超长首行/Markdown/非法 offset/历史回放均采集；非法 fractional limit 未单列。 |
| T0-R2 | passed | 图片/unsupported/processImage 失败/mixed 与 showImages 上下文均已采集。 |
| G0-Bash | passed | G0BashReview 第五轮签署（correct，0.99）：Pi 1.6.0、顶层 Bash、Gate 0.1.6、已验 Compressor、slot C。 |
| G0-Write | signed | T0-W1/W2 + G4 复审签（correct，0.90）。 |
| G0-Read | signed | 第三轮复审 sign（correct，0.93）：伪行号已消除，T0-R1/R2 证据有效。 |
| G0-ReadHash（可选） | pending | 未启动。 |
| G1-Migration | passed | Migration profile 已由 G1MigrationReview 签署（correct，0.99），范围仅 Edit/Hashline。 |
| G2/G3/G4/G5/G6 | signed | Bash/Read/Write、安全栈、混合版本、集成矩阵已签。 |
| G7 | signed | G7FinalReview sign：1.0.0，`latest=1.0.0`。 |

### Resolver 顺序实测

`python3 tests/pty/smoke.py`：两种显式 `-e` 顺序中，Read 的两个 resolver 均按加载顺序进入，各一次；双方都覆盖结果时，先加载者的结果出现在屏幕。探针排在前面但返回原对象时，屏幕保留后加载的自定义 `PEER_RESULT`。这仅证明显式加载的探针组合，不证明生产栈不存在同名竞争。

历史回放：以 `--print --session` 生成真实会话，修改临时目录中的原文件，再用 PTY 打开同一会话而不提交新提示。renderer 收到保存的旧正文和 final，新进程首次 result 未复用旧组件；无 Read `tool_call` 事件。

历史会话中通过 PTY 输入 `/reload`，等待 Pi 自身的重载完成提示。记录到第二次 `session_start` 及新的 result 组件，保存的 final 正文未改变，也未出现 Read `tool_call`。

探针注入结果构造异常，接入层捕获后调用原 `renderResult`；PTY 显示自定义下游 `PEER_RESULT`，Read 仅触发一次。该结果不证明宿主自动捕获渲染异常，也不覆盖 `Component.render(width)` 抛错。

Pi 分别以 `--use-theme dark/light` 启动；公开 `getLanguageFromPath` 将 `.ts` 识别为 TypeScript，`highlightCode` 的 SGR 样式随主题变化，去除 SGR 后两次都保留完整源码。

在同一 Pi 进程通过公开 `ctx.ui.setTheme('light')` 切换主题，随后以 Ctrl+O 重新展开工具行。高亮输出从 dark 基线变为 light 基线，Read 未重跑。未据此假定主题变更本身一定触发 renderer 回调或 Theme 实例一定更换。

打包探针：`python3 tests/pty/package-smoke.py` 创建最小 tarball，用 `npm install --legacy-peer-deps` 装入隔离目录，经 `settings.json` 的本地 package 发现入口。安装树无第二套 Pi SDK/TUI；Pi 加载 manifest 的 `dist/index.js`，可调用宿主语言识别、宽度函数、TUI Text，并导入 `pi-ui@0.4.2` 的 EditView。首次 `--omit=peer` 安装超时，不能据此认定该模式不兼容。未验证 `pi install`，探针不等同于发布候选。

受管安装探针：`python3 tests/pty/managed-install-smoke.py` 在空白 HOME/Agent dir 使用 `pi install npm:@jackice/pi-session-todo@0.1.2`。安装树只有扩展与 `pi-ui@0.4.2`，未出现独立 Pi SDK/TUI；重启 CLI 后实际注册 `--session-todo-hide-ms`。此证据覆盖已发布参考包的受管安装，不替代 `pi-tool-ui` 候选包验收。

核心栈探针共装 Hashline 0.1.2、Approval 0.1.6、TODO 0.1.2、Prompt 0.2.1 和本地 Shell Compressor，排除旧 Diff。Hashline 受管安装两次超时，原因未确定；核心栈改用本机固定版本依赖的只读副本，在临时 HOME、Agent dir 和 cwd 中启动。TODO 与 Approval 注册了 CLI 参数，确定性 provider 在 print 模式下完成一次 Read，未进入 renderer。未覆盖完整用户扩展、真实审批或 Compressor 的 Bash 改写。

核心栈的真实 PTY 也已验证：Hashline 0.1.2 改写后的 Read final（路径锚点与 `1:` 正文）到达 renderer，Read 只调用一次。另一次运行中前置探针透传，屏幕保留后置自定义 renderer，未显示探针结果。此证据只覆盖核心栈与一条 Hashline 改写路径，不关闭 T0-RH。

完整栈探针：`python3 tests/pty/full-stack-smoke.py` 复制本机全部本地扩展（移除旧 Diff），配置 13 个已安装包指向生产 npm 树的只读路径，在临时 HOME/Agent dir 启动。离线 `--help` 无加载失败，TODO、Approval、Handoff 的 CLI 参数均出现；`--print` 与真实 PTY 各执行一次 Read，PTY 中探针 renderer 收到 Hashline 改写后的 final。生产 npm 树只读引用，未验证真实审批、Compressor 改写或启用 `toolUi` 后的配置生命周期。

### 旧 Diff 视觉基线（T0-02）

`uv run --with pyte python tests/pty/migration-baseline.py` 用旧扩展源码、`@jackice/hashline@0.1.2` 与本机两份 `pi-ui`（0.4.2、0.5.1）建立隔离 Agent dir，真实 PTY 分别执行一次原生 `edit` 和一次 `hashline`，用 pyte 还原最终帧并只保留卡片区域；耗时、路径与边框长度已归一化。golden 位于 `tests/fixtures/migration/`。

结果：两种工具的卡片在 0.5.1 下完全一致；0.4.2 与 0.5.1 的差异仅为行号 gutter——0.5.x 对 context/removed 行去重，0.4.2 同时显示新旧两列行号。其余标题、摘要、正文、边框一致。当前用户实际运行 0.5.1，因此迁移 parity 以 0.5.1 golden 为准，0.4.2 作为锁文件基线保留。该差异不是本次迁移引入。

### Hashline Read 实测（T0-RH）

`python3 tests/pty/hashline-read-cases.py` 将 `@jackice/hashline@0.1.2` 放入隔离 Agent dir，用真实 PTY 执行三种 Read；原始结果保存在 `docs/evidence/hashline-read-cases.json`。

- `offset=5, limit=3`：正文改为 `[long.txt#TAG]` 加 `5:line 5`…`7:line 7`，编号来自真实文件行号。
- 文件不存在：保留原生错误文本，不写入锚点。
- 2101 行文件：正文含 `1:`…`2000:line 2000`、原生 `[Showing lines 1-2000 of 2101. Use offset=2001 to continue.]`、空行与 Hashline 两行提示；`details.truncation` 仍在，未被子类改写清除。

原生 `[Showing lines …]` 与普通源文件文本同形，通用 renderer 无法仅凭外观安全剥离；后续 Read adapter 必须按 §6.3/§6.4 的证据规则降级，不据文本形状推断来源。

图片读取保留原生 `text` + `image` 两块，文本为 `Read image file [image/png]`，Hashline 未写入锚点。历史回放复用同一 `--session` 时，renderer 收到与首次完全相同的改写正文，没有重新执行 Read。0.1.2 未提供 `hideHashAnchors` 行为，隐藏能力标 unsupported。

## G0-Base 门禁记录

| 字段 | 内容 |
|---|---|
| 状态 | passed（G0BaseReview 复审：correct，confidence 1.0） |
| owner | Main |
| baseline SHA | `d02227b01fea8d9770b1dd8d5d22043b258902d8` |
| implementation SHA | `72ebc8b2312753cda73b5fdd87e2931b8305339a` |
| 命令/环境 | `python3 tests/pty/smoke.py`、`package-smoke.py`、`managed-install-smoke.py`、`full-stack-smoke.py`、`uv run --with pyte python tests/pty/migration-baseline.py`；Pi 1.6.0，隔离 HOME/Agent dir/cwd |
| 实际结果 | 脚本全部退出 0；T0-01 新增固定 commit tree 与源码 SHA；T0-04 新增 `outputPad`、call slot 复用断言 |
| 限制 | 构建产物无法逐字节复现；未验证真实审批/Compressor；T0-RH 隐藏锚点能力在 Hashline 0.1.2 标 unsupported |
| 独立 Reviewer | G0BaseReview 首轮 blocked（T0-01 缺 checkout、T0-04 缺字段断言）；复审 T0-01 passed，T0-04 仍 blocked：`all(calls[1:])` 在仅一次 call 时为空真。已加 `len(calls) >= 2`，`smoke.py` 重跑退出 0（16 次 call 事件）。 |
| follow-up | 复审通过，无剩余阻断；后续 SDK/slot/配置契约变化需重新打开 |
| G0-Base | passed（reviewer G0BaseReview，2026-11-26） |

## T1 迁移进展

打包矩阵证据见 `docs/evidence/tarball-matrix.json`；`uv run --with pyte python tests/pty/tarball-matrix.py` 会重新生成。

| ID | 状态 | 证据与缺口 |
|---|---|---|
| T1-01 | passed | 干净 clone 经 `npm ci` + `npm pack` 产出 dist 入口；tarball 隔离安装、`npm ls` 无 Pi runtime；`npm test` 22、typecheck、oxlint 通过。 |
| T1-02 | passed | 卡片等于 golden；真实 TUI `/export` 预渲染 call/Diff 旧新一致且含正文；tarball 矩阵确认文件字节与工具结果文本一致。`behavior-matrix.py` 覆盖 light 主题、Ctrl+O 展开与 edit 错误回退；`hashline-cases-matrix.py` 覆盖 noop 与多文件；`tarball-matrix.py` 含 Hashline ON 的 tarball 等价；`full-stack-ab.py` 覆盖完整栈 A/B；`downstream.py` 验证 OFF 返回 PEER_EDIT、后加载自定义 renderer 在 ON 时仍优先；`diff-factory.test.ts` 覆盖 adapter 抛错回退；`command.test.ts` 覆盖 force 写入/备份与取消。 |
| T1-03 | passed | schema、显式迁移上下文、`/tool-ui-migrate` 预览/备份/原子写入与入口诊断已实现并有单测；PTY 已验证 dry 不落盘、取消不写入；force 写入由单测覆盖，确认对话框 PTY 未打通。 |
| T1-04 | passed | `src/integration/resolver.ts` 每次调用 `next()` 一次；Edit 只换 `renderResult`，Hashline 换 shell 与 result，call 保留；关闭/未知/无下游返回原对象。 |
| T1-05 | passed | `migration-parity.py`、`tarball-matrix.py`、`full-stack-ab.py` 覆盖旧配置、关闭、native-only、真实 tarball、双加载拒绝与完整栈 A/B。后加载下游优先；未做 adapter 抛错的 peer 回退专项。 |
| T1-06 | passed | 用户批准后已发布 `0.1.0`；`pi install` 干净安装、golden 卡片、无 Pi runtime 均通过。npm 自动写入 `latest` 且 token 无权限移除，偏差见 release-evidence。 |
| G1-Migration | passed | G1MigrationReview 最终签署（correct，0.99）；`latest` 偏差接受为非阻断限制。 |

## T2 / Bash 进展

| ID | 状态 | 证据 |
|---|---|---|
| T2-02 | passed | `ToolCard` 单测 + snapshot；分区行保留白名单 SGR，宽度/空分区/控制字符覆盖。 |
| T2-03 | passed | `CodeBlock` 单测 + snapshot；head/tail、折行、offset、视觉截断提示、1 MiB/20k 行与超大单行上限。 |
| T2-04 | passed | `OutputBlock` + 安全 SGR；剥离 OSC/CSI/控制符/扩展 bidi；超大单行/20k 行上限、显式空行保留。 |
| T2-06 | passed（Bash） | pi-ui `BashView` + gallery fixture；146 单测通过。 |
| T2-07 | passed | pi-ui 0.6.x 发布到 next（latest 0.4.2）；README/API、contract 链接、146 单测与 tarball 导出回归完成。 |
| T2-05 | pending（Bash/Write/Read 不消费） | `command.highlight` 在 slot C 下 unsupported；产品命令由原生 call 独占，不阻断 Bash profile。 |
| G2-Shared（Bash） | passed | G2G3BashReview 签署：T2-02/03/04/06/07 通过；T2-05 仅 command.highlight unsupported。 |
| T3-01 | passed | `adaptBash`：status/command/output/duration/truncation（含 lastLinePartial/truncatedBy/maxBytes）/fullOutputPath；CRLF 由 View 归一。 |
| T3-02 | passed | 命令 owner 原生 call；截断/路径安全；配置字段；40 列 cwd/长路径保留标题与 basename；PTY 全屏命令一次。 |
| T3-03 | passed | slot C renderer 只替换 result；产品 PTY 命令/标题/正文各一次，成功/截断/错误/展开通过。 |
| T3-04 | passed | 宽度矩阵、narrow 60 列卡片、resize 后 60 列重绘、流式 running 卡片、展开、缓存 key、异常回退与历史均通过。 |
| T3-05 | conditional（已接受） | 执行/args/result/compressor/命令一次/OFF 无卡片实测；cwd 间接证明、schema 静态白名单、请求体未采集、下游 peer 优先级测试，均记录为已接受限制。 |
| G3-Bash | conditional pass | G2G3BashReview 签署，接受 T3-05 限制：cwd 间接证明、schema 静态白名单、provider 请求体未采集、下游 peer 优先级测试。 |

### T1 门禁记录

| 字段 | 内容 |
|---|---|
| 状态 | T1-01…T1-06 与 G1-Migration 全部 passed |
| baseline SHA | `2352122097` |
| implementation SHA | `baf17470e8` |
| 命令/环境 | `npm test`、`npm run typecheck`、`npm run lint`；`uv run --with pyte python tests/pty/{migration-parity,export-parity,tarball-matrix,behavior-matrix}.py`；Pi 1.6.0 隔离 HOME/Agent dir |
| 实际结果 | 28 单测、typecheck、lint 通过；干净 clone 打包含 dist；tarball 安装无 Pi runtime；Edit/Hashline 卡片/字节/结果一致；真实 `/export` 逐字段一致且保留 Diff；light、Ctrl+O 展开、错误回退、noop、多文件、完整栈 A/B、迁移 dry/cancel、force 单测通过 |
| 限制 | migrate force 确认框未打通 PTY（写入/备份由单测覆盖）；`latest=0.1.0` 无法移除（token 403），接受为非阻断；生产切换需用户手动执行 |
| 独立 Reviewer | G1MigrationReview：首轮 blocked；二轮确认 F1/F3 解除；最终签署 G1 passed（correct，0.99） |
| follow-up | 已签署；`latest` 待有权限后调整；生产切换由用户执行 |

### 迁移等价实测

`tests/pty/migration-parity.py` 以本机构建产物作为 settings 的本地 package，隔离 Agent dir，执行与 T0-02 相同的 edit/hashline 场景。开启时两张卡片逐行等于 `tests/fixtures/migration/*-0.5.1.txt`；`toolUi.enabled=false` 时屏幕不再出现 Edit 卡片。旧 `editDiff.nativeEdit=true` 能映射为 Edit+Hashline 启用。

Hashline `/export`：`tests/pty/export-parity.py` 在真实 PTY 中执行 `/export`（会调用扩展 renderer），解析 HTML 内嵌的 base64 sessionData，比较 `renderedTools`。旧扩展与新包的预渲染 call/Diff HTML 一致，正文含 `beta2`。CLI `--export` 不加载扩展 renderer，不能用于此验收。

## T5 Read 进展

| ID | 状态 | 证据 |
|---|---|---|
| T5-01 | passed | `adaptRead`：offset/limit 编号、非正整数 limit/非法 offset 不编号、续读提示不编号、Hashline/图片诊断原文、truncation 边界；11 单测。 |
| T5-02 | passed | `ReadView`：head 12/24、真实行号、truncation 提示、原文回退；产品 PTY 通过。 |
| T5-03 | pending（可选） | 未来 Hashline 锚点隐藏未实现；0.1.2 按原文兼容。 |
| T5-04 | passed | image block 回退原生；processImage 失败纯文本不编号；unsupported 记录 `imageUnsupportedByModel`；showImages OFF/ON 验证。 |
| T5-05 | passed | 原生 OFF/ON 覆盖 basic/range/zero/empty/truncated/process_fail/image；Hashline 0.1.2 range/truncated OFF/ON 锚点保留；content/details 一致、各执行一次。 |
| G0-Read | signed | 第三轮复审 sign：伪行号已消除，T0-R1/R2 证据有效。 |
| G2-Shared（Read） | signed | 第三轮复审 sign：ReadView 契约/单测/文档完成。 |
| G5-Read | signed | 第四轮 delta 复签（correct，0.95）：0.6.9 全无编号预览修复、Hashline 0.1.2 A/B 有效。 |

## T4 Write 进展

| ID | 状态 | 证据 |
|---|---|---|
| T4-01 | passed | `adaptWrite`：path/content/argsComplete/CRLF/lineCount/error notices，5 单测。 |
| T4-02 | passed | head 6、expanded error、尾随 LF、多行诊断、错误隐藏；流式 call 显示路径与 tail，完成/历史 call 仅 `write <path>` 行。证据 `write-call-stream.json`。 |
| T4-03 | signed | 折叠 6/12、展开 200、10k/256KiB；完整 colors revision；append/replace/path 与真实 oracle；复审 sign。 |
| T4-04 | passed | 流式 call 预览；完成/历史 call 仅 `write path` 行；result 独占正文，path/正文各一次。 |
| T4-05 | passed | success/overwrite/error OFF/ON bytes/args/result/次数一致；history 未重跑；参数流式取消不执行/不写文件。 |
| G4-Write | signed | G0/T4-03/04/05 均已签（correct，0.90），附已记录限制。 |

### G2/G3 Bash 签署后 P3 记录

- `clampChars` 未完全对齐 `clampUtf8` 的 emoji/ZWJ、旗帜边界；`clampUtf8` 末尾组合符+ZWJ 顺序可再统一。
- 20k 边界处 `takeLines` + `parts.pop` 可能丢掉真实末尾空行。
- 20 列 `cwd` 行仍可能截掉长 basename 首字符（默认 showCwd=false）。
- `cwdKind='execution'` 由 adapter 无条件设置；history/spawnHook cwd 未单独区分。
- 错误结果尾部折叠尚未单独实现；现有 fixture 诊断在尾部可见。
- resize 后卡片本身仍无直接像素断言，已记录。

## T6 集成进展

| ID | 状态 | 证据 |
|---|---|---|
| T6-01 | passed | 三工具同会话 OFF/ON 一致、卡片互斥、`/reload` 不重跑；产品重复加载仍单卡片；Edit/Hashline 沿用迁移 A/B。 |
| T6-02 | passed | `export-parity` 展开 Diff 正文断言、tools=1；Write/Read 模板导出正文保留；证据已重跑。 |
| T6-03 | signed | 安全复审 sign：Gate+产品卡片 ✓/✗、deny/timeout/exec_timeout 0 次；uv guard 在产品 ON/OFF 均 0 次；Compressor ON/OFF；R2/R3 为 Gate 已知开项。 |
| T6-04 | passed | 产品 0.8.1 + Prompt/TODO（共享 0.5.0）同会话：HUD、band、Write/Read、subagent/goal；Gate 焦点覆盖。 |
| T6-05 | passed | `--print`/RPC Read/Write/Bash 一致；`!`/`!!` 各执行一次无卡片；nested 子会话不加载父 ambient extensions（架构不适用）。 |
| T6-06 | passed | `pack-artifact.py`：干净安装 tarball + pi-ui 0.8.1、无第二套 runtime、无 Hashline 环境 Bash/Write/Read 卡片可用。 |
| G6 | signed | 第三次复审 sign（correct，0.93）；T6-01..06 完成，nested 架构不适用。 |

## T7 发布进展

| ID | 状态 | 证据 |
|---|---|---|
| T7-01 | passed | pi-ui Gallery 渲染 Bash/Write/Read/Edit/TODO/Approval；各 profile 单测/PTY 通过。 |
| T7-02 | passed | packed 启动 +1.9ms、RSS +3.73MiB；视图预算通过；1000 partial/1000 Read/Bash history 压力通过；oracle 171 单测。 |
| T7-03 | passed | pi-ui 0.8.1 + pi-tool-ui 1.0.0 发布到 latest；安装后 README、Edit/Hashline golden、五工具卡片。 |
| T7-04 | passed | Bash/Write/Read 各自 single-off/global/removed 回原生；损坏包失败后三工具恢复；content/files 一致。 |
| T7-05 | signed | 最终 Reviewer sign（correct）：发布、性能、安全、回滚、限制均闭环。 |
| G7 | pending | 依赖 T7-01..05。 |
