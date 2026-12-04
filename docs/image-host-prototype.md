# Pi 宿主 tmux 图片原型

原型位于同级 `pi-tmux-host-prototype`。基线是 Pi v1.7.0 提交 `fb0fe823539f6d04850f6e34748c01f01f212e1f`。原型工作树保留未提交变更，不影响全局 Pi 安装。

## 实现

- 原生工具结果在展开、非流式、允许显示且原生协议未启用时，可为单张 PNG 创建预览。通过 `PI_TMUX_IMAGE_PROTOTYPE=1` 在隔离 tmux 会话中启用，未设置时沿用原路径。输入继续由真实 read 提供。
- 工具组件输出 Unicode 占位符行。两种 TUI 驱动在布局与覆盖层合成后、写入显示帧前提交上传及虚拟 placement；替代帧写出后按 ID 删除未引用图片。
- 退出前先关闭预览并提交文字替代帧。Fullscreen 的退出 transcript 重放也禁止新上传，避免把失效占位符或第二次上传留给 shell。
- 每个 pane 在同一隔离 tmux server 中有独立的 ID 范围。重新连接后可用 `/tmux-image-refresh` 切到该 pane 的新一组 ID。刷新不向当前客户端发送旧组的删除命令。单个 TUI 最多有四组 ID（首次启动加三次刷新）。

## 已验证

| 检查 | 结果 |
|---|---|
| 原型仓库 `npm run check` | 通过。 |
| `node --test packages/tui/test/tmux-image-frame.test.ts` | 10 项通过，覆盖 100 次同尺寸重绘、resize 只更新 placement、定向清理、分区 ID、有界刷新、分片写入失败后停发、上传中取消，以及真实 stdout 管道关闭回调。 |
| coding-agent 回归 | 工具结果组件与设置选择器两个直接相关测试文件 50 项通过；修正 child_process mock 与回归测试设置夹具后，全量 Vitest 374 个文件通过、6 个跳过，3,274 项通过、53 项跳过。全量测试需允许 localhost 监听。 [结果记录](evidence/tmux-image-prototype-coding-agent-focused.json) |
| 相关 TUI 回归 | 终端图片、fullscreen、覆盖层及原型测试共 173 项通过。 |
| Pi 源码与合成 PTY | fullscreen/regular 各 4 项通过。覆盖展开、折叠、再展开、正常退出，及原型关闭、宿主禁图、显式禁协议。独立重绘压力测试两种模式各输入 100 个字符并逐帧等到同步输出结束；预览开启时总图形命令仍只有生命周期所需的上传、放置和定向清理，100 个输入帧期间没有新增图形命令。 [矩阵证据](evidence/tmux-image-prototype-pty.json) · [100 帧压力证据](evidence/tmux-image-redraw-stress.json) |
| Pi 源码与真实 tmux 3.8 | 两种模式各 4 项通过。覆盖单 pane 提交顺序、左右及上下分屏的不同 ID 和定向删除，以及重连后手动刷新。新客户端收到新 ID，旧 ID 未被引用。 [证据](evidence/tmux-image-prototype-tmux.json) |
| Pi 源码与真实 tmux 3.8 resize | fullscreen/regular 均通过。pane 从 24×12 缩至 8×4 时保持 image ID，仅定向删除旧 placement 并更新一次 placement，未上传图片，邻 pane 没有图形字节。合成外层 PTY 还验证 terminal width 100→8→100 的缩窄与恢复。 [真实 tmux](evidence/tmux-image-resize-real-tmux.json) · [PTY](evidence/tmux-image-pty-resize.json) |
| 真实 tmux 分屏、缩放与重连回归 | fullscreen/regular 的单 pane、左右/上下分屏与重连均通过，新 pane 图片 ID 隔离；重连后手动刷新才重新上传，未尝试在新客户端删除旧 ID。 [矩阵证据](evidence/tmux-image-real-tmux-matrix.json) |
| 真实 tmux 运行时透传切换 | fullscreen/regular 均在图片资源分配前把 `allow-passthrough` 从 `on` 切到 `off`，确认无 APC 和占位符；再切回 `on` 并执行 `/tmux-image-refresh`，同一次 read 恢复上传/placement。另有 fullscreen/regular 场景在已有图像资源时关闭 passthrough、关闭期间刷新，再恢复同一 client；验证关闭期间无图形命令，已有资源 ID 保留为“清理待处理”，不承诺此时立即擦除 overlay；恢复同一 client 后旧 ID 定向删除先于重传与 placement。client 身份变化时不向新 client 删除旧 ID。该跟踪 ID + Kitty 定向删除策略与 OMP 一致，延迟清理补充了 passthrough 暂不可达场景。真实 tmux + 合成 PTY 证据验证字节顺序，不证明终端 ACK 确认删除。 [22 场景矩阵](evidence/tmux-image-real-tmux-matrix.json) |
| Pi 分屏端到端字节透传 | 完整 Pi regular-mode 左右分屏的本机复现中，`allow-passthrough=on` 时两个 pane 原始输出均包含 upload/placement，但外层 client PTY 未收到；隔离分屏演示改用 `all` 并在 client attach 后启动 Pi，直接 PTY relay 随后确认两 pane 的 upload 与 placement 均到达同一外层 PTY（2 uploads、2 placements、2 个默认 ID placement）。这是分屏演示 server 的设置，不要求修改用户全局 tmux 配置；`all` 可能透传隐藏 pane 的序列，Pi 的可见 pane 能力门仍负责阻止隐藏 pane 发图。字节透传已验，Ghostty 像素显示仍需实际终端确认。 [分屏透传复验](evidence/tmux-image-prototype-split-attach-race.json) |
| tmux pane 间图形 ID 路由 | tmux 3.8 合成 PTY 探针用 shell pane 发送固定测试 ID `8388608`；该 ID 的 owner 命令与可见邻 pane 及隐藏 `allow-passthrough=all` pane 的同 ID 定向删除均转发至同一个外层 PTY，说明 tmux 不隔离各 pane 的 Kitty ID 命令。该固定 ID 只用于证明透传路径，不代表当前 OMP 风格随机分配器。探针未启动 Pi 图片上传或模拟终端执行删除，故只证明冲突命令可达。 [路由与碰撞证据](evidence/tmux-image-passthrough.json) |

## 复跑

原型依赖通过 `npm ci --ignore-scripts` 安装。当前工作树用同版本已安装的 pi-ai 包补齐了源码运行所需的忽略文件 `packages/ai/src/providers/data/`，包括 `.manifest.json`。新工作树可按 Pi 仓库文档执行模型数据 hydrate，再从 pi-tool-ui 运行：

```bash
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --lifecycle
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --history
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --session-switch
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --tree
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --real-tmux
```

`--real-tmux` 需要允许创建临时 Unix socket，使用隔离 server、UTF-8 和真彩色声明，退出只清理测试进程。

## Ghostty 人工视觉验收

在 **Ghostty 的外层终端**执行以下命令。启动器创建并清理自己的临时 tmux server，无需编辑常用配置。

```bash
cd /Users/jackice/dev/src/github.com/jackice/pi-tool-ui
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --demo fullscreen
```

1. 等待 `TMUX_IMAGE_PROBE_DONE` 后按 Ctrl+O。图片应位于 read 结果内，四个象限按左上红、右上绿、左下蓝、右下黄排列。
2. 输入几个字符后用 Ctrl+U 清空。预览应稳定。按 Ctrl+O 折叠，检查没有残影，再展开验证恢复。
3. 按 Ctrl+D 退出，观察 shell 无残影。使用 `--demo regular` 重复一次。
4. 将两个模式的展开和折叠结果分别记录为截图或观察记录。该启动器退出或脱离后会销毁自己的测试会话；重连验证由 `--real-tmux` 单独复跑。

### passthrough 关闭与恢复视觉验收

每个模式分别运行一次，命令在 Ghostty 外层终端执行：

    python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --demo passthrough --tui-mode fullscreen
    python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --demo passthrough --tui-mode regular

1. 等待图片显示；按 tmux 前缀键 Ctrl+B，再按大写 P 关闭隔离 server 的 passthrough。
2. 在 Pi 输入 /tmux-image-refresh。图片可能暂时仍覆盖在文本上，这是预期的：通道关闭时不承诺立即擦除，也不会发删除命令。
3. 再按 Ctrl+B、大写 O 恢复 passthrough，然后再次运行 /tmux-image-refresh。
4. 通过条件：恢复刷新后图片正常显示在 read 结果位置、没有裸协议文本或错误图片；关闭期间的旧 overlay 被恢复流程清理。按 Ctrl+D 退出，demo 只清理其临时 tmux server。

本 demo 不修改常用 tmux 配置。它先 attach client，再用 tmux 的 `respawn-pane -e` 显式传递预览开关、probe 日志路径和 Ghostty 身份变量给 Pi，避免 pane 启动时丢失环境变量。启动时的 tmux 状态栏会显示 client、passthrough 与 server 环境信息。视觉步骤确认 Ghostty 的关闭/恢复表现；命令顺序与旧 ID 定向删除由 [真实 tmux 22 场景矩阵](evidence/tmux-image-real-tmux-matrix.json) 独立检查。

用户 2026-12-02 提供的 `Recording 2026-12-02 at 17-05-32.mp4`（17.23 秒，SHA-256 `ca1f9bd0ecb28673adbf1dd281d99f758db8591345fc15a2743b480418fb353f`）确认 fullscreen demo 启动后显示四色 PNG，方向为红/绿/蓝/黄，无裸协议文本；状态栏显示单 client、`allow-passthrough=on` 和 `TERM_PROGRAM=ghostty`。这关闭了启动与首图展示问题；录像未明确展示 passthrough off/on 的延迟清理流程。 [录像证据](evidence/tmux-image-prototype-ghostty-startup.json)

用户 2026-12-02 提供的 `Recording 2026-12-02 at 18-33-17.mp4`（83.67 秒，SHA-256 `f38093014504e03ec0a91280557ec0a43290d37b66a5b32dd1c9da4cb00ac181`）依次启动了 regular horizontal/vertical split、tree/session 导航和 passthrough demo。分屏画面中仅一个 pane 显示四色图，另一 pane 未见图像；各 demo 随后返回 shell。导航画面未观察到 `/tmux-image-probe-switch empty` 与 `history` 操作；passthrough demo 未观察到 Ctrl+B P/O 及刷新操作。该录像证明启动命令可运行，并提供单 pane 绘制的部分视觉证据；不验收双 pane 图像、regular 导航、pane resize/zoom 或 passthrough 恢复。 [录屏审查记录](evidence/tmux-image-prototype-ghostty-regular-matrix-partial.json)

用户随后指出分屏的一个 pane 没有显示图片。`Recording 2026-12-02 at 18-40-28.mp4`（17.27 秒，SHA-256 `e813ce0c3f97a9aabcc1c7eb0a8cc29c04a119c992e610efb2418a4a1bf14ae4`）确认两个 pane 都显示 read 结果及 expanded 状态，但截图中只有左 pane 有图，右 pane 没图。该场景按分屏视觉验收失败记录；真实 tmux 目前只核对了两 pane 的上传/placement 字节和不同 ID，没有验证 Ghostty 的实际绘制。分屏 demo 已补上第二 pane 完整环境变量传递及逐 pane 操作提示，需在修正后复录。 [分屏失败视觉证据](evidence/tmux-image-prototype-ghostty-split-failure.json)

后续 `Recording 2026-12-02 at 18-55-15.mp4`（8.96 秒，SHA-256 `b3f182bb0c4676b3d198bdfcce439e240ff82ff11c461999a64e657967d6c65a`）在环境传递修正后仍显示左 pane 有图、右 pane 无图；两个结果均显示 expanded。故环境传递不是充分修复，分屏视觉验收继续 **FAIL**。demo 已加入逐 pane trace；trace 必须在 tmux client 退出后查看，避免污染 TUI。 [修正后复现记录](evidence/tmux-image-prototype-ghostty-split-failure-185515.json)

用户 2026-12-02 提供的 `Recording 2026-12-02 at 20-27-41.mp4`（23.23 秒，SHA-256 `931aa31d1f2fd4291f4ce58b5eb32e553e49f6e64c9392f55e82371a1817da68`）显示首次采样时仅左 pane 的输出处于 expanded，右 pane 仍 collapsed；稍后两个 pane 均显示 collapsed，最终 trace 的图形计数为零。复核脚本发现它在 tmux client 仍占用终端时把 SPLIT TRACE 直接打印到同一个 TTY，录屏中的 trace 文字覆盖了 Pi 界面；因此这次的图形计数和屏幕状态不能用于判断 host 是否发出 Kitty 序列，记录为 **INCONCLUSIVE**，而非实现验收失败。脚本已改为 client 退出后才打印，并把每 pane 的 read/result/expanded 状态与 PTY 原始图形字节并列记录；下一次结果可区分自动展开失败、预览渲染未调用和图形输出缺失。 [录屏诊断记录](evidence/tmux-image-prototype-ghostty-split-harness-202741.json)

用户随后提供的 horizontal split trace 显示：左右 pane 都完成了 read，图片结果和 expanded 状态也均正常；左 pane 发出 upload/placement/placeholder，右 pane 的三项均为零。根因是 live demo 继承了 PTY 合成测试的 `mock-bin/tmux`：mock 对所有 pane 都固定回报 `%0`，右侧 `%1` 因目标 pane 不匹配而被能力探测拒绝。已修正 live demo 的两个进程都使用真实 PATH 中的 tmux；合成 PTY 测试仍使用 mock。 [分屏 PATH 根因记录](evidence/tmux-image-prototype-split-path-diagnosis.json)

host 诊断曾发现初始 pane 缺少 `TERM_PROGRAM`，已修正启动环境传递。用户提供的分屏 trace 显示两个 pane 均发出 upload、placement 和 placeholder，但 Ghostty 截图确认两边均无图片。尝试按 OMP 的 placement ID 与 SGR 58 下划线色编码后，画面仍为空；该 tmux client 报告 `xterm-256color`，tmux 的 `usstyle` 能力可能未启用。原型现改用 Kitty 默认 placement ID 0，避免依赖 SGR 58。最新用户 trace 确认两 pane 均发出 upload、默认 ID 的虚拟 placement 和 288 个占位符单元格；pane 原始输出仍无法确认 tmux 是否将 APC 转发给 Ghostty。验收脚本现用 PTY relay 记录 tmux client 的外层输出，并统计实际到达 client PTY 的 Kitty APC，使下一次 trace 能区分 tmux 转发失败与终端绘制失败；最终栅格显示仍需视觉验收。 [双 pane 协议与首次显示观察](evidence/tmux-image-prototype-split-first-paint-observation.json)

### 上传中取消与后续图片

```bash
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --demo cancel
```

此 demo 仅在隔离原型中将 PNG 上传分片间隔设为 30 ms，默认原型上传不变。启动后自动展开带有效 PNG ancillary padding 的首图，在上传中折叠并取消，观察定向删除后重新展开，然后发起第二次 read。第二次 read 返回反向四色 PNG。完整录像已确认出现 `CANCEL DEMO COMPLETE`，Ghostty 中反色第二图完整显示并持续稳定；视频视觉证据与 PTY/tmux 字节证据一并验收。

该 demo 的真实 tmux 3.8 + 合成外层 PTY 自动交互回归已通过：首图 ID `8388608` 被定向删除，第二个 ID `8388609` 上传并 placement，第二次 read 完成，见 [取消 demo 流程证据](evidence/tmux-image-prototype-cancel-demo-flow.json)。可用 `python3 tests/pty/tmux-image-cancel-demo.py` 复跑。该结果只证明 tmux/PTY 流程，Ghostty 实际解码和绘制仍须人工确认。

用户录像 `Recording 2026-12-01 at 20-42-33.mp4`（SHA-256 `63719384e9575ebd04cd240912eb87b63f0f995fb15392bf1593e8c3b8849ff9`）确认 Ghostty 绘制了 cancel demo 的大型 padded 首图；未看到第二次读取完成标记或反色第二图，故仅作为部分视觉证据，不能关闭 G0-12。 [录像审查记录](evidence/tmux-image-prototype-cancel-ghostty-partial.json)

后续录像 `Recording 2026-12-01 at 20-52-42.mp4`（42.16 秒，SHA-256 `ae0ab1038c48ba876163544683947a0f87723b3f23a2ba8249639253f67b2c21`）记录了自动 cancel 流程：Ghostty 显示 `fixture-next.png` 的读取结果、黄/蓝/绿/红反色四象限图、`TMUX_IMAGE_PROBE_NEXT_DONE` 及 `CANCEL DEMO COMPLETE`，后续片段中图像仍完整可见。结合相同 demo 的真实 tmux/PTY 删除与不同 ID 上传/placement 证据，G0-12 通过。 [完整视觉证据](evidence/tmux-image-prototype-cancel-ghostty.json)

用户在 2026-12-01 提供同一隔离会话的两张 Ghostty 截图。第一张确认 demo 启动、真实 read 完成且初始未出现图片。第二张确认预览位于 read 结果下方，接近正方形，左上红、右上绿、左下蓝、右下黄，未见裸协议文本或重复图片。展开截图附件名为 `codex-clipboard-448e3c0a-1125-4638-9bcc-ddf795bad3a9.png`，SHA-256 为 `77d94644000138c6616eba8aae886a25be8a9ec895219753b6eca785b885bf60`。原图保留在验收会话。

用户提供的录像 `Recording 2026-12-01 at 13-50-51.mp4`（9.97 秒，SHA-256 `c0ec82e8655249deb9150390fe72bb8256a181885e20c4b70c314ed1dcca3ceb`）补齐了 fullscreen 的单 pane 生命周期。退出后 shell 中可读到启动命令的 `--demo fullscreen` 参数和 `[exited]`。

| 录像位置 | 观察结果 |
|---|---|
| 开头 | 四色图完整显示。 |
| 约 2 秒 | 折叠后四色图消失，原图区域未见残影。 |
| 约 3–6 秒 | 多次展开和折叠，图像按状态恢复和清除，未见重叠。 |
| 约 7 秒起 | 返回 shell，原图区域未见残影。 |

fullscreen 单 pane 展示、折叠、恢复和退出视觉通过。录像未覆盖普通输入触发的重绘、overlay、滚动或分屏视觉。

用户提供的 `Recording 2026-12-01 at 13-54-20.mp4`（12.07 秒，SHA-256 `bdd898f11676b6733a4d618f72a37d09946ec4a3b8c4ce9e071ccdaf7b928b4d`）记录了 `--demo regular`：

| 录像位置 | 观察结果 |
|---|---|
| 约 5–7 秒 | read 完成，初始折叠时无图片。 |
| 约 7.2 秒 | 展开后显示一张方向正确的四色图。 |
| 约 8.0 秒 | 折叠后无可见残影。 |
| 约 8.7 秒 | 再次展开，四色图恢复。 |
| 约 9.2 秒起 | 再折叠，随后退出至 shell，未见残影。 |

这段 regular 录像确认单 pane 展示、折叠、恢复及折叠后退出。

用户提供的 `Recording 2026-12-01 at 14-02-04.mp4`（49.73 秒，SHA-256 `b33287f139bfa0b971705b5fb0fa39c512a83c45b37877bd7beeab89da2a78b2`）补验两种模式：

| 录像位置 | 模式和观察结果 |
|---|---|
| 约 5–7 秒 | regular 保持图片展开，随后直接返回 shell。原图区域无可见残影。 |
| 约 16–28 秒 | fullscreen 输入和编辑文字时，四色图持续显示，未见重复、错位或残影。 |
| 约 29–39 秒 | fullscreen 缩短窗口后滚动，图像随内容移出视口，再滚回时绘制完整。改变窗口高度和还原后未见残影。 |

两种模式的单 pane 展开展示、折叠恢复、展开态直接退出均已有实机证据。fullscreen 的输入重绘、窗口高度变化与视口滚动也已验证。

用户提供的 `Recording 2026-12-01 at 14-05-35.mp4`（16.17 秒，SHA-256 `1aabe1dbf33750899f8b3655aec18b64bee23d0fb5fc51702528123ac9149b11`）补验左右分屏和 pane zoom。约 2–5 秒切换两个 pane，约 6–7 秒状态栏出现 zoom 的 `Z`，约 8 秒恢复左右分屏，随后又切换一次 zoom。四色图始终停留在 Pi 所在 pane，另一 pane 无可见越界或残影。另一 pane 为 shell，双图片的资源隔离仍以真实 tmux 字节测试为证据。

### 上下分屏与双图

```bash
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --real-tmux
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --resize
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --pty-resize
```

真实 tmux 用例需要本机允许创建 Unix domain socket；测试使用独立临时 server，不连接或修改用户现有 server。pane resize 更新 placement 的协议结果已验证。Ghostty 中 pane 自身 resize 后像素几何变化尚无单独录像；已录制的视觉范围是左右/上下分屏、pane zoom 和终端窗口高度变化。

```bash
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --demo fullscreen --split vertical
```

从 Ghostty 外层终端启动。两个 pane 都出现 `TMUX_IMAGE_PROBE_DONE` 后，分别按 Ctrl+O 展开。按 Ctrl+B 再按方向键切换 pane。上方依次为红、绿、蓝、黄；下方依次为黄、蓝、绿、红。清空上方输入框后按 Ctrl+D 退出上方 Pi，下方图片应完整保留。该用例的上下分屏字节验证已在 fullscreen 和 regular 通过。

用户录像 `Recording 2026-12-01 at 14-16-39.mp4`（26.19 秒，SHA-256 `455bacd4c28334ba11b1f19290b8c29d94d937bf38ca3df553ce6fda4330df2f`）补齐 Ghostty fullscreen 双图视觉证据。约 6–8 秒两张不同配色的图在上下 pane 同时显示。约 20 秒仍能看到两图，约 22 秒上方 Pi 退出、下方接管窗口后，黄蓝绿红图完整保留，未见上方图残影。约 24 秒退出到 shell，未见图像残留。

### Pi 覆盖层

重启 `--demo fullscreen`，按 Ctrl+O 展开图片，运行 `/tmux-image-probe-overlay`。覆盖层显示紫色底和 `TMUX_IMAGE_OVERLAY`。检查覆盖区看不到四色图，按 Escape 后检查原图完整恢复。也可在 `--demo regular` 中重复。两种模式已用 `--overlay` 通过合成 PTY 验证覆盖时无图片占位符，关闭后重新上传。 [覆盖层字节证据](evidence/tmux-image-prototype-overlay.json)

用户录像 `Recording 2026-12-01 at 14-10-07.mp4`（5.92 秒，SHA-256 `eb8f33461f56f55b55ec9b9fecec364eb448fe4d6479bf23ba6f5c5d1906e326`）补齐 Ghostty 单 pane 覆盖层证据。约 2.6 秒紫色 Pi 覆盖层出现，覆盖区域没有四色图穿出。约 3.9 秒覆盖层关闭，原图四个象限完整恢复，未见残影。该录像按前序 fullscreen 流程记录，画面未显示启动参数，regular 的独立覆盖层视觉验收仍缺。

用户提供的 regular 录像 `Recording 2026-12-01 at 14-22-40.mp4`（9.53 秒，SHA-256 `ef72bf41a6310df1cbbe1c20bfcffe77f51063463885f54953aeab6bf8d3be25`）显示紫色覆盖层两次打开及关闭。逐帧检查未观察到任一四色象限在覆盖前或关闭后出现。本段只能确认覆盖层可开关，无法判断图片遮挡和恢复，regular 视觉用例仍待有效样本。

用户补录 `Recording 2026-12-01 at 14-26-04.mp4`（16.56 秒，SHA-256 `bb15cb8a91dae1c54816b3727b347fa834cf9aa00e8b2359c42d0b3976a07cc6`）。约 3–4 秒四色图可见，约 5 秒紫色覆盖层无图像穿透，约 6 秒关闭后原图恢复。约 12–13 秒再次复现遮挡和恢复。录像末尾的 `--demo regular` 确认模式。regular 单 pane 覆盖层视觉通过。

### 会话与树导航

可先运行合成 PTY 字节回归，覆盖两种 TUI 模式；从 `pi-tool-ui` 仓库根目录执行：

```bash
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --tree
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --session-switch
```

2026-12-02 复跑通过：tree 与 session-switch 的 fullscreen、regular 各执行一次 read，均观察到三轮 `t/p/d` 上传、放置、删除序列及 6 次无变化重绘。该回归验证协议字节和历史状态协调，不检查终端像素、残影或录像完整性。

从 Ghostty 外层终端（不能已在 tmux 内）启动以下命令，进行独立视觉验收。临时会话由 demo 独立保存，退出时清理。

```bash
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --demo fullscreen --navigation tree
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --demo fullscreen --navigation session
```

1. 等待 `TMUX_IMAGE_PROBE_DONE`，按 Ctrl+O 展开四色图。
2. 运行 `/tmux-image-probe-switch empty`。tree 退回到 read 前，session 切到空会话。两条路径都应撤下四色图。
3. 先按 Ctrl+U 清空编辑区，再运行 `/tmux-image-probe-switch history`。原图应完整恢复。保持展开，按 Ctrl+D 退出，检查 shell 无残影。

用户录像 `Recording 2026-12-01 at 15-01-29.mp4`（70.66 秒，SHA-256 `bada342e0f1efb8887f1e7e9164f90743dd24b6a083b5f757c86dbfe9edf64f2`）确认 fullscreen 的两条导航路径：

| 路径 | 录像观察 |
|---|---|
| 树导航 | 约 16 秒展开时可见四色图，约 18 秒退到 read 前已无图。约 42 秒返回原分支后图像完整，约 53 秒回到 shell 无残影。 |
| 同进程会话切换 | 约 57.4 秒显示原图，约 64.8 秒切到空会话后无图，约 67.8 秒切回后原图完整，约 69 秒回到 shell 无残影。 |

退出后 shell 分别显示 `--demo fullscreen --navigation tree` 和 `--demo fullscreen --navigation session`。regular 两条导航路径均已有 PTY 字节证据，尚缺该模式的独立 Ghostty 录像。

**regular 导航视觉验收（待录制）**：分别从 Ghostty 外层终端启动以下命令，每条单独录屏。不要在当前 tmux session 内运行，因为 demo 会创建独立 tmux server 并要求交互式终端。

```bash
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --demo regular --navigation tree
python3 tests/pty/tmux-image-prototype.py --prototype ../pi-tmux-host-prototype --demo regular --navigation session
```

每次看到 `TMUX_IMAGE_PROBE_DONE` 后，按 Ctrl+O 展开四色图；运行 `/tmux-image-probe-switch empty`，确认图片撤下；按 Ctrl+U 清空编辑区，再运行 `/tmux-image-probe-switch history`，确认原图在原位置完整恢复；保持展开并按 Ctrl+D 退出，确认回到 shell 后没有残影。tree 路径应实际退回 read 前的分支，session 路径应切到空会话后再回到保存 read 的会话。验收记录需包含启动命令、模式、图片撤下/恢复/退出画面；任一步骤失败或证据未录制，该视觉项仍为待验收。PTY 字节测试已覆盖两种 regular 导航状态变化，但不能替代以上 Ghostty 绘制及残影检查。

## 上传中断

同步图形写入失败后，当前 TUI 的 tmux 图形通道停发。该帧和后续帧移除图形占位符，不继续发送 placement、删除或其他上传，也不在原通道重试。测试在第二段写入抛错并断言这一行为。ProcessTerminal 将 stdout 的异步写入错误回调传给原型。收到错误后，原型标记通道失效并请求重绘以移除占位符。单测在已排队的上传及放置之后注入延迟错误，确认观察到错误后无新图形命令。额外用独立子进程关闭真实 stdout 管道，观察到系统错误经 ProcessTerminal 回调交给图形通道，之后没有新命令。已经交给 stdout 的字节无法撤回；另用 `--disconnect` 关闭真实 PTY master。关闭前收到上传和放置，关闭后观察到系统 EIO，回调后无新增图形命令。两种故障测试均未检查 Ghostty 的图形接收确认。

取消边界：原型限制每图 base64 数据为 256 KiB、每 attachment epoch 总量 512 KiB、每片 4096 字符（整个 epoch 最多 128 片）；超预算图片使用文字回退。多段上传逐片等待 1 ms 让出事件循环，计时器等待总量约 127 ms，不包含事件循环调度或 stdout 背压。上传中暂时隐藏占位符且不发送其他图形命令。图片折叠或离开帧时，对当前 image ID 发 `a=d,d=I,q=2` 中止，然后继续后续图形命令。帧测试覆盖首片后取消；真实 PTY 输入和真实 tmux 3.8 + 外层 PTY 测试均在 64 片上传期间送入取消输入，确认未发送首图末片、定向删除先于第二图，第二图完整上传并放置，证据见 [取消 PTY 记录](evidence/tmux-image-prototype-cancel-pty.json) 和 [真实 tmux 取消记录](evidence/tmux-image-prototype-cancel-real-tmux.json)。完整 Ghostty+tmux 取消录像确认自动取消后第二次 read 完成、反色四象限图完整显示并稳定，G0-12 原型视觉验收通过；证据见 [取消 demo 流程](evidence/tmux-image-prototype-cancel-demo-flow.json) 和 [Ghostty 视觉记录](evidence/tmux-image-prototype-cancel-ghostty.json)。Kitty 规范和 Ghostty 1.4.0 上游回归测试均确认 delete 会终止未完成传输；证据见 [取消协议审计](evidence/tmux-image-prototype-cancel-protocol.json)。 [PTY 断开证据](evidence/tmux-image-prototype-disconnect.json)

## 原型边界

当前证据证明 Pi 宿主可协调图形批次和原生帧。用户提供的 Ghostty 截图与录像确认实际四色绘制、左右/上下分屏、pane zoom、终端窗口高度变化及双图退出后的保留行为。源码原型通过真实 tmux 3.8 验证 pane 从 24×12 缩至 8×4 时更新 placement 而不重传图片，合成外层 PTY 也验证缩窄和恢复终端宽度。尚未单独录制 Ghostty 中 pane 本身 resize 后的像素几何变化。Pi 源码 prototype 现会在实际 read 图片预览候选出现时查询目标 pane 的有效 `allow-passthrough`、可见 client、单客户端数量与 client termname；真实 tmux 3.8 的 fullscreen/regular 22 个场景验证支持时绘制，2026-12-02 复跑全部通过；详见 [真实 tmux 场景矩阵](evidence/tmux-image-real-tmux-matrix.json)，passthrough off、未知 termname、多客户端和隐藏 pane 均 fail-closed，隐藏 pane 显现后手动刷新恢复。真实 Pi PTY 通过设置 UI 关闭 `Show images` 验证定向删除，关闭菜单后图片持续隐藏且 read 文本保留；重新开启后同一 read 恢复上传和 placement。模拟配置矩阵也验证 opt-out、初始 `showImages=false`、显式协议关闭时无额外能力查询。Pi TUI 有进程级共享 ID 分配器；冲突注入单测覆盖同 pane 两 frame 争用、独立删除和重连 ID 保留。早期协议探针确认 tmux 3.8 会把 Kitty `I=` 分配回复送往到达时聚焦的 pane，而不保证回到请求方；因此当前实现不使用终端分配 ID，而像 OMP 一样给 Kitty APC 设置 `q=2`，不消费 ACK。保留的输入缓冲测试覆盖协议形状的分片回复，但 ACK 关联不属于当前资源 ID 策略。图片 ID 分配已改为 OMP 风格的 24-bit 随机起始 seed；同一进程内仍由共享 allocator 防止重用，图形 APC 使用 `q=2`，因此不依赖 tmux ACK 路由。两个独立进程样本生成不同 ID；用相同 seed 强制时仍能复现相撞（[探针和证据](evidence/tmux-image-same-pane-process-collision.json)）。这与用户接受的 OMP 概率性资源 ID 策略一致，但不提供终端全局唯一性保证；非协作 Kitty 发送方仍属于已接受的低概率碰撞风险。原型在测试实例中预先开启透传，同一测试 server 内的两个 Pi 进程已验证隔离。重连需手动刷新，旧客户端资源无法在新客户端清理。透传关闭期间旧 ID 保留为待清理资源；同一 client 恢复并刷新后先定向删除再重传/放置，关闭期间不承诺即时视觉擦除。外部配置变化自动探测、重连和隐藏 pane 自动恢复不属于首版范围；手动刷新恢复已按首版策略验证。历史、跨模式覆盖层视觉矩阵以及缓存逐出仍待验证。原型配置和宿主改动尚未作为生产接口冻结。 [ACK 输入回归](evidence/tmux-image-assigned-id-stdin.json)
