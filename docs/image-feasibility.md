# Pi 1.7.0 tmux 图片可行性

v2.0 P0（2026-12-07）已复测 Pi 1.8.0：G0-A 通过（H1–H5，退出清理路径经维护者批准）；G0-B/C 仍未完成，G0 整体仍为 **BLOCKED**。以下为 v1.3/Pi 1.7.0 历史结论。

G0 当前仍为 **BLOCKED**。真实内置 `read` 已在 Pi 的公开工具 renderer 路径复现。官方 Pi 1.7.0 包没有与工具结果帧协调的图形提交及清理生命周期；直接从组件返回 DCS 的候选路径被宿主作为图片行处理，未通过设计门禁。独立源码原型新增了宿主拥有的 `createImagePreview` 接口并通过多项检查，但尚未成为官方 Pi 接口。用户已接受按 oh-my-pi 对齐的进程随机起始 ID 与概率性碰撞风险；这不代表终端全局唯一性保证。其余 G0 门禁通过前，不能据此启动面向官方包的生产发布。

## 复跑

在 pi-tool-ui 根目录执行：

```bash
python3 tests/pty/tmux-image-host.py
```

可用 `--pi /absolute/path/to/pi` 明确二进制。探针创建临时 Pi 设置、生成 16×16 四色 PNG，并通过 Pi 自带的 faux provider 离线执行一次内置 `read`。分别运行 fullscreen 和 regular，每种模式覆盖六种场景。该 PTY 探针模拟 tmux 探测环境，不启动 tmux server 或 Ghostty 客户端。日志只保留计数和结构字段。 [运行结果](evidence/tmux-image-host-pty.json)

基线为 Pi 1.7.0、pi-tui 1.7.0、macOS、Node 25.9.0。本机安装 tmux 3.8 和 Ghostty 1.4.0。pi-ui 0.9.2 的 HEAD 为 `8b93018633280fcd391c55104924ce4ed00f58c7`，pi-tool-ui 1.2.5 的 HEAD 为 `047f29ef7c53feb4e042d68711f3caca42095cca`。两仓库均使用现有工作树，包含用户已有未提交修改。探针通过 `-e` 单独加载。

## 独立 tmux 转发验证

在允许创建 Unix socket 的环境执行：

```bash
python3 tests/pty/tmux-image-passthrough.py
```

探针启动 tmux 3.8 独立 server 与合成 PTY 客户端，验证可见/隐藏 pane 的 `off`、`on`、`all` 有效配置。可见 pane 在 `on` 时转发，隐藏 pane 在 `on` 时不转发、覆盖为 `all` 后转发。新增同窗口双 pane 检查：可见但非活动的发起 pane 在 `on` 和 `all` 下都能发出 APC。每个 pane 写入独立标记，确认透传字节为 0 的场景确实执行了探针。正常结束清理测试 server。 [转发计数](evidence/tmux-image-passthrough.json)

这项验证证明 `allow-passthrough=on` 只有在目标可见时可用。后续在同一版本的两个可见 pane 中，从发起 pane 透传 Kitty 终端分配 ID 请求 `I=919`，再由合成外层客户端注入 `i=8390123,I=919;OK` 应答。发起 pane 保持焦点时收到完整的 23 字节；在请求后切焦点时，完整应答进入邻 pane，发起 pane 收到 0 字节。该结果验证真实 tmux 的输入路由，未测 Ghostty 自身生成或接收应答。Pi TUI 已有 APC 分帧和通用输入监听；本轮修复并测试大写 `I=` 应答头的分片缓冲，但仍缺图形 ACK 的请求归属与跨 pane 可靠路由。当前原型继续使用静默模式，生产接口不能把回包当作请求 pane 的可靠确认。 [分配式 ACK 输入回归](evidence/tmux-image-assigned-id-stdin.json)

## 独立 Pi 宿主原型

原版 Pi 的公开扩展路径仍受 G0 约束。独立 v1.7.0 工作树已通过真实 read 的宿主帧提交流程验证，两种模式均通过合成 PTY 及真实 tmux 转发测试。该原型需要 Pi 源码改动。用户提供的 Ghostty 截图及录像已确认 fullscreen 和 regular 单 pane 的四色绘制、折叠、恢复及退出清理。两种模式均已有展开态直接退出证据。fullscreen 的输入重绘、窗口高度变化和视口滚动已有实机记录。左右分屏与 pane zoom 已有单图 Ghostty 录像。Pi 覆盖层开关已有一组 Ghostty 录像。上下分屏双图及先后退出已有 Ghostty fullscreen 录像。regular 覆盖层已有独立 Ghostty 录像。完整终端资源所有权仍待验证。 [原型实现、证据与复跑](image-host-prototype.md)

## G0 结果

| 用例 | 状态 | 证据 |
|---|---|---|
| G0-01 原生基线 | NOT RUN | 尚无 Ghostty＋tmux 实机基线。 |
| G0-02 图形与占位符 | PASS（Pi 源码原型） | 用户 Ghostty 录像确认四色 PNG 位于 read 结果下方，红/绿/蓝/黄方向正确，无裸协议文本；tmux client 报告 `xterm-256color`、passthrough `on`，Ghostty 身份变量已传入。该项验证原型首图展示；公开 API 与发行包验收属于 G0-10。 [Ghostty 启动视觉证据](evidence/tmux-image-prototype-ghostty-startup.json) |
| G0-03 真实 read 与合成结果 | PASS | Pi 源码＋离线 faux provider 的 fullscreen/regular PTY 均验证真实内置 read 只执行一次，首次展开各上传并 placement 一次；6 次普通重绘没有新增图形命令。折叠会定向删除，重新展开重新上传，退出再清理。公开 `registerTool` 用例按标准 blocks 返回 `text,image,text,image,text`，fixture 分别为 16×16 与 320×180；宿主预览组件在两段图片间保留文本位置，使用两个不同 image ID 各上传/placement 一次。关闭预览的基线与启用预览后的 provider 工具结果 payload 逐 block 比较一致（文本、顺序、MIME 及图片 SHA-256 均一致）。组件测试 42 项通过，root TypeScript 检查通过。重跑命令：`python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype` 和 `python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --image-order`。 [fullscreen/regular read 生命周期矩阵](evidence/tmux-image-prototype-pty.json) · [混合顺序与 payload 对照](evidence/tmux-image-order-prototype.json) |
| G0-04 重绘 | PASS | 源码宿主路径把图形提交放在帧协调阶段，不把 DCS 放进普通 renderer 行。Fullscreen/regular 合成 PTY 各逐字符输入 100 次，每次均收到完整帧结束标记；图片可见期间无额外图形命令，基线关闭预览也无图形输出。用户 Ghostty fullscreen 录像覆盖长文本编辑，图像持续显示且未见重复、错位或残影。 [100 帧重绘证据](evidence/tmux-image-redraw-stress.json) · [Ghostty 视觉记录](image-host-prototype.md#已验证) |
| G0-05 窗格与 resize | PASS | Ghostty 录像确认左右分屏、pane zoom、上下分屏双图及终端窗口高度变化时图像未越界或残留。源码原型在真实 tmux 3.8 中分别验证 fullscreen/regular 单 pane、左右/上下双 pane 和重连；pane 从 24×12 缩至 8×4 时，仅对同一 image ID 定向删除旧 placement 并更新 placement，无重复上传，邻 pane 图形字节为零。合成外层 PTY 另验证宽度缩小至 8 列再恢复 100 列时 fullscreen/regular 均正确更新 placement。当前没有单独录制 Ghostty 中 pane 本身 resize 后像素几何的录像；该项视觉补充不影响字节级 resize 和已有分屏/zoom 视觉验收结论。 [真实 tmux 分屏与重连矩阵](evidence/tmux-image-real-tmux-matrix.json) · [真实 tmux pane resize](evidence/tmux-image-resize-real-tmux.json) · [外层 PTY resize](evidence/tmux-image-pty-resize.json) · [Ghostty 视觉记录](image-host-prototype.md#已验证) |
| G0-06 滚动、折叠与 overlay | PASS | Ghostty fullscreen/regular 录像均确认折叠后无残影、再次展开可恢复；fullscreen 录像确认滚出视口再滚回后图像完整。Pi overlay 的 fullscreen/regular 合成 PTY 均验证覆盖期无图形占位符、关闭后恢复。Ghostty fullscreen 与 regular 录像均确认覆盖层不透出四色图，关闭后原图完整恢复。 [fullscreen/regular 生命周期和滚动](image-host-prototype.md#已验证) · [overlay PTY](evidence/tmux-image-prototype-overlay.json) · [Ghostty 覆盖层视觉记录](image-host-prototype.md#pi-覆盖层) |
| G0-07 生命周期 | PASS（Pi 源码原型） | 源码 PTY 已在 fullscreen/regular 验证 reload 保持既有图片、不重跑 read；/new 先提交无占位符帧再定向删除；历史 JSONL 重开在源 PNG 删除后恢复图片、read 次数为 0；同进程新会话切换及树导航先清理旧 placement、返回时恢复图片，均未增加 read。源码检查确认 tree 事件在新 leaf/context 安装后发出；reload/new 的 session_shutdown 在旧会话失效前发出；正常退出先执行 TUI stop（图片定向清理仍可写入），再 dispose runtime 并 flush stdout。Ghostty fullscreen 的同进程切换、树导航和退出视觉通过。证据仅针对包含宿主扩展的 Pi 1.7.0 源码原型；未修改的官方 Pi 包不具备该图片宿主回调。 [切换](evidence/tmux-image-prototype-session-switch.json) · [树导航](evidence/tmux-image-prototype-tree.json) · [历史恢复](evidence/tmux-image-prototype-history.json) · [reload/new 与退出](evidence/tmux-image-prototype-lifecycle.json) |
| G0-08 regular/fullscreen | BLOCKED | 已有 Ghostty 视觉证据：fullscreen 单图折叠/恢复/退出及输入、终端高度变化、滚动（[14-02-04，5–39 秒](</Users/jackice/Downloads/Recording 2026-12-01 at 14-02-04.mp4>)）；左右分屏与 pane zoom（[14-05-35，2–8 秒](</Users/jackice/Downloads/Recording 2026-12-01 at 14-05-35.mp4>)）；fullscreen overlay（[14-10-07，2.6–3.9 秒](</Users/jackice/Downloads/Recording 2026-12-01 at 14-10-07.mp4>)）；上下双图与退出后保留（[14-16-39，6–24 秒](</Users/jackice/Downloads/Recording 2026-12-01 at 14-16-39.mp4>)）；regular 单图折叠/恢复/退出和展开态直接退出（[13-54-20，5–9.2 秒](</Users/jackice/Downloads/Recording 2026-12-01 at 13-54-20.mp4>)、[14-02-04，5–7 秒](</Users/jackice/Downloads/Recording 2026-12-01 at 14-02-04.mp4>)）；regular overlay 遮挡/恢复（[14-26-04，3–13 秒](</Users/jackice/Downloads/Recording 2026-12-01 at 14-26-04.mp4>)）。Fullscreen 树导航和同进程会话切换另见 [15-01-29，16–69 秒](</Users/jackice/Downloads/Recording 2026-12-01 at 15-01-29.mp4>)。仍缺 regular 的 pane resize、分屏/zoom、滚动、历史恢复、session/tree 导航视觉，以及两模式完整同等场景矩阵；PTY/字节级覆盖不能替代这些实机视觉项。 [原生 Pi PTY 基线](evidence/tmux-image-host-pty.json) · [原型 fullscreen/regular PTY 矩阵](evidence/tmux-image-prototype-pty.json) · [详细录像审查](image-host-prototype.md#已验证) |
| G0-09 配置矩阵 | PASS（手动刷新恢复；自动检测不在首版范围） | fullscreen/regular 真实 tmux 3.8 共 22 个场景覆盖 passthrough off、未知终端、多客户端、隐藏 pane、设置开关、运行时透传切换及恢复。已有资源在透传关闭期间标记为“清理待处理”；不可达时不承诺立即擦除，也不发送图形命令。同一 client 恢复并手动刷新后先定向删除旧 ID，再重传与 placement；attachment 变化时不向新 client 删除旧 ID。PTY 字节顺序通过；该跟踪 ID + Kitty 定向删除策略与 OMP 一致，待清理队列是传输暂不可达时的补充。tmux 外部配置修改没有通知 Pi 的事件，因此首版以手动刷新恢复，不要求轮询或自动恢复；重连及隐藏 pane 同样采用手动刷新。`q=2` 不提供终端 ACK。headless print/json 已验证 0 图形命令、0 占位符；RPC/server 等非交互模式若纳入目标范围须另补测。 [配置/探测调用计数](evidence/tmux-image-capability-prototype.json) · [真实 tmux 22 场景矩阵](evidence/tmux-image-real-tmux-matrix.json) · [headless print/json](evidence/tmux-image-prototype-headless.json) · [原生 Pi PTY 矩阵](evidence/tmux-image-host-pty.json) |
| G0-10 API、许可证、依赖 | BLOCKED（本地构建/打包审计通过，公开契约待冻结） | Pi TUI 与 coding-agent unbundled build 均通过；生成声明包含通用的 `TUI.createImagePreview`/`supportsImagePreview` 与生命周期控制，以及可选 `ToolRenderContext.createImagePreview`，两包 `npm pack --dry-run` 均列入声明/实现。未新增运行时依赖，OMP/Pi MIT 来源审计通过。阻塞点已收窄为公开 API 兼容性承诺和导出入口冻结：两个 prototype 包仍为 `1.7.0`，coding-agent 对 pi-tui 精确依赖 `1.7.0`，发布需协调版本组并由上游确认 API；dry-run 不等于发布包安装验收。 [包构建与打包审计](evidence/tmux-image-package-audit.json) · [宿主契约](image-host-contract.md) · [上游实现审计](image-upstream-audit.md) · [Pi 原型接口](../../pi-tmux-host-prototype/packages/coding-agent/src/core/extensions/types.ts) |
| G0-11 pane 与资源所有权 | PASS（按用户接受的 OMP 概率性 ID 策略；不保证全局零碰撞） | 真实 tmux 验证多客户端与隐藏 pane 时 fail-closed，pane 显现后手动刷新恢复；双 pane 独立 ID/定向删除、resize、重连及同进程冲突处理通过。ID 分配已由确定性 pane 范围改为匹配 OMP 的 24-bit 随机起始 seed（每个图形帧 seed 间隔 `0x10000`，图像 ID 递增）；同一进程仍由共享 allocator 避免重复。两个独立 Node 进程随机起始的复跑样本得到不同 ID；同 seed 强制测试确认碰撞仍可能发生，记录于 [跨进程 ID 探针](evidence/tmux-image-same-pane-process-collision.json)。所有图形 APC 使用 `q=2`，不依赖 tmux 回传 ACK。用户接受 OMP 同等风险模型后，跨进程/非协作发送方间的极低概率碰撞作为已知剩余风险记录，不再要求全局唯一性证明；若要求零碰撞，须重新打开此门禁。
| G0-12 串行提交和取消 | PASS | 原型每片等待 1 ms 让事件循环处理输入；512 KiB/epoch 的计时器等待总量约 127 ms，不含事件循环调度和 stdout 背压。上传期间图片离开帧时向同一 image ID 发 `a=d,d=I,q=2`，取消 APC 排在下一条图形指令前。10 项帧测试通过。真实 PTY 输入、真实 tmux 3.8 + 外层 PTY 测试和取消 demo 自动交互均确认定向删除先于后续图像上传/placement，见 [取消 PTY 证据](evidence/tmux-image-prototype-cancel-pty.json)、[真实 tmux 取消证据](evidence/tmux-image-prototype-cancel-real-tmux.json) 和 [取消 demo 流程](evidence/tmux-image-prototype-cancel-demo-flow.json)。用户提供的 Ghostty 录像显示自动取消后读取 `fixture-next.png`，反色四象限图完整显示并出现 `TMUX_IMAGE_PROBE_NEXT_DONE` 与 `CANCEL DEMO COMPLETE`，后续画面保持稳定，见 [Ghostty 视觉证据](evidence/tmux-image-prototype-cancel-ghostty.json)。真实 tmux 3.8 fullscreen/regular 单 pane、双 pane 与重连矩阵通过，见 [异步 tmux 矩阵](evidence/tmux-image-prototype-async-tmux.json)。Kitty 规范及 Ghostty 1.4.0 上游 `kittygfx delete aborts chunked image load` 回归测试确认 delete 会终止未完成上传，并可随后复用 ID 完成新传输；审计记录见 [取消协议证据](evidence/tmux-image-prototype-cancel-protocol.json)。 |

具体宿主缺口和恢复执行条件见 [宿主契约](image-host-contract.md)。P1/P2 以 G0 全部通过为前提。
