# 图形探针的宿主契约

## Pi 1.7.0 已确认行为

- 公开 `ToolRenderContext` 提供 `toolCallId`、行级 `state`、`showImages`、`isPartial`、`expanded` 和 `invalidate()`。`invalidate()` 重建行后请求绘制。已查看的 renderer API 只有 call/result 和 render shell，没有帧提交回调、图形输出上下文或 per-component dispose。
- `ctx.ui.custom()` 等 UI 工厂可以获得 TUI，但工厂属于其他 UI 表面。`requestRender()` 和 `terminal.write()` 均返回 void，缺少能从工具结果使用的有序图形提交确认。未发现符合计划要求的路径 A。
- 宿主在扩展 `renderResult` 返回后仍处理原始图片块。默认 tmux 探测没有原生图形上传。两种屏幕模式下，强制 Kitty（配置或环境变量）均观察到原生上传。显式 `terminal.images=false` 覆盖强制 Kitty 环境变量。
- 强制 Kitty 且 `terminal.showImages=false` 时，两种模式均无原生上传，但 fullscreen 发出一条宿主 Kitty 清理指令。验收需分别统计上传/放置、宿主清理和扩展命令。
- 路径 B 的真实工具组件成功输出原样 DCS 和占位符各一次。DCS 在宿主 `visibleWidth()` 中占 7 列，底层 `isImageLine()` 还将其识别为原生图形行。Unicode 占位符本身宽 1。原样输出不足以建立布局、重绘与删除契约。
- Pi 1.7.0 源码检查与 tmux 图片 PTY 探针确认：reload/new 会先等待旧会话 abort，再发 `session_shutdown`，执行宿主 `beforeSessionInvalidate` 后才 dispose 旧 session；reload 的新 runtime 随后发 `session_start`。树导航在新 leaf/context 安装及 finalized context 刷新后发 `session_tree`。正常退出先 `ui.stop()`（其中 TUI 图片 runtime 在终端 stop 前定向清理），再 `runtimeHost.dispose()` 并 flush stdout；信号退出先 dispose 扩展 runtime，再 stop TUI 并 flush。源码原型对 fullscreen/regular 的 reload/new、历史恢复、切换与树导航已做 PTY 回归；Ghostty fullscreen 已视觉确认 session/tree 清理与恢复。该顺序属于修改后的源码原型，未修改的官方 Pi 发行包仍无 `createImagePreview` 宿主能力。 [生命周期 PTY 证据](evidence/tmux-image-prototype-lifecycle.json) · [会话切换](evidence/tmux-image-prototype-session-switch.json) · [树导航](evidence/tmux-image-prototype-tree.json) · [历史恢复](evidence/tmux-image-prototype-history.json)

## 恢复 G0 所需契约

提供公开的、可从实际工具结果使用的图形通道，或提供经过同等验证的替代方式。图形命令须脱离普通文本的宽度、裁剪与样式处理。通道应能串行化上传并使占位符在提交后显示，在折叠、替换和退出时先撤销占位符再安排仅针对拥有资源的清理。

接入后先重跑六组 PTY 用例，再补真实 Ghostty＋tmux 矩阵，包括强制重绘、两 pane 所有权、隐藏/显现、退出和重连。当前阶段没有承诺任何生命周期事件组合能够提供提交屏障。

## 供 Pi 上游评审的最小变更范围

优先评估在 Pi 内部增加 tmux Kitty 后端，复用其现有原生图片组件和 TUI 绘制生命周期。若采用此路径，Pi 负责选择图形协议、有效透传与终端资源所有权，工具结果的原生图片布局仍需支持图文原序和折叠。该方向已在独立 Pi v1.7.0 工作树完成单张 PNG 原型，并通过两种宿主模式和真实 tmux 的字节顺序检查。正式支持范围仍待冻结。 [原型记录](image-host-prototype.md)

若保留扩展后端，最小公开能力由三个契约组成：

1. 扩展可为一条工具结果声明接管哪些标准图片块，由宿主同步抑制这些块的原生追加。原始 `content`、历史记录和模型输入保持原样。
2. 扩展可提交有界、具备身份与 generation 的图形批次。宿主将图形命令与当前帧串行化，独立于普通文本布局，并明确提交成功、已取消与不可达的语义。上传与放置完成后，宿主才允许对应占位符上屏。
3. 宿主在工具行替换、退出及终端 epoch 变化时提供可观察的生命周期。撤销屏幕引用后安排拥有资源的定向清理，明确已提交清理和目标已不可达的区别。

最小验收样本是同一个真实 read 返回的 PNG，在 fullscreen/regular 中保持单张图，重复重绘只上传一次，切换会话和退出时不影响第二个 pane。新增上游接口后的首轮验证继续使用 [G0 探针](../tests/pty/tmux-image-host.py)。

### G0-03 合成结果边界

Pi 原型现为公开 `ToolRenderContext` 提供可选的 `createImagePreview(data, mimeType, widthCells?)`。该工厂由宿主按图像设置、展开/终态、错误态和 PNG 类型统一门控；扩展 renderer 可按 `result.content` 顺序组合文本组件和宿主预览组件，不接触终端写入或私有字段。源码 PTY 验证 fullscreen/regular 均能按 `text,image,text,image,text` 顺序放置两张图，各上传及 placement 一次、ID 不同。离线 faux provider 在工具执行后看到的有序 block 序列和图片哈希，与禁用宿主预览的基线完全相同。证据与复跑命令见 [G0-03 验收记录](image-feasibility.md#验收状态)。


## tmux 下的终端应答归属

tmux 3.8 的真实 server 测试用合成外层客户端注入 Kitty APC 应答。现已将请求/应答改为 Kitty 规范的终端分配 ID 形状（`I=<number>` 与 `i=<assigned id>,I=<number>;OK`），并重跑透传矩阵。应答逐字节转发到到达时当前聚焦的 pane；切换焦点后，应答进入邻 pane，即使原请求来自另一可见 pane。该证据验证 tmux 路由，不验证真实终端是否支持 ID 分配。Pi TUI 已有 APC 分帧与通用 `addInputListener()`，本轮修复了 stdin 缓冲器对大写 `I=` ACK 头的识别，并覆盖每个延迟分片点；但尚无图形应答的 typed correlation、跨 pane 路由、请求超时与迟到应答恢复契约。仅解析图像 ID 无法补偿原请求 pane 收不到应答。tmux 维护者在 [#4386](https://github.com/tmux/tmux/issues/4386) 与后续 [#5530](https://github.com/tmux/tmux/issues/5530) 均说明 passthrough 不是可依赖的查询/应答通道；#5530 还记录 tmux 自身终端探测可能截断嵌套应用的同形回复。 [应答路由证据](evidence/tmux-image-passthrough.json) · [分配式 ACK 输入回归](evidence/tmux-image-assigned-id-stdin.json)

截至 2026-12-02 复核 [#5530 的关闭记录](https://github.com/tmux/tmux/issues/5530)：关联的 [`f583451`](https://github.com/yuriteixeira/dotfiles/commit/f5834515c4321749bf12f7f39fd46deab97b0dd4) 是报告者个人 dotfiles 中调整 tmux 按键绑定，以避开损坏应答残片触发快捷键；它不是 tmux 上游的响应路由修复。关闭该问题不能作为 tmux 已提供 pane 级 Kitty 回包归属的证据。

## Kitty 上传中的取消边界

Kitty 图片上传由带 `m=1` 的首片开始，只有最后一片 `m=0` 才结束分片传输。Kitty 规范明确要求：若上传尚未完成时收到图形删除命令，终端必须中止部分上传。本机 Ghostty app 的 `Info.plist` 版本为 1.4.0；对应上游 tag 的 `graphics_exec.zig` 在每个 delete action 处理前无条件销毁未完成加载，并包含 `kittygfx delete aborts chunked image load` 回归测试：首片后删除、确认加载状态清空，再以同 ID 开始并完成新传输。协议和上游行为证据见 [取消协议审计](evidence/tmux-image-prototype-cancel-protocol.json)。

原型现已在每个 Kitty 分片后等待 1 ms，让事件循环处理键盘和传输错误；每 attachment epoch 最多 512 KiB，因此最多 128 片，计时器引入的等待合计约 127 ms（不包含事件循环调度和 stdout 背压）。上传未完成时暂时抑制图像占位符和其他图形命令。若下一帧中图片已折叠或不可见，则对正在上传的 image ID 发 `a=d,d=I,q=2`，之后才恢复图形队列。10 项帧测试、真实 PTY 输入取消、真实 tmux 3.8 双 pane/重连矩阵均通过；PTY 取消记录确认首图未发末片、同 ID 删除先于第二图，第二图完整上传和 placement。Ghostty 1.4.0 + tmux 取消 demo 录像确认第二次 read 完成、反色图片完整显示且后续稳定，G0-12 的原型视觉验收通过。证据见 [取消 PTY 记录](evidence/tmux-image-prototype-cancel-pty.json)、[真实 tmux 取消记录](evidence/tmux-image-prototype-cancel-real-tmux.json) 和 [Ghostty 取消视觉记录](evidence/tmux-image-prototype-cancel-ghostty.json)。

## Pi 1.8.0 官方包 P0 复测（2026-12-07）

本轮只验证官方发行包，不修改 Pi、不使用私有帧钩子。图片显示路径不写裸 stdout；退出清理候选路径使用公开 `TUI.terminal.write`（底层 stdout），仅限 `terminal-write` 运行。基线：Pi 1.8.0（`/Users/jackice/.bun/install/global/node_modules/@earendil-works/pi-coding-agent`）、pi-tui 1.8.0、tmux 3.8、Ghostty 1.4.0、Node 25.9.0；pi-ui `fd527b50f94d42af4e327cc4a3955edb741778be`、pi-tool-ui `89f5c7a4848276cce0da49a7d442a58effbf243d`，两仓库工作树在探针开工前干净。探针为 [provider](../tests/pty/tmux-image-official-provider.ts) 与 [runner](../tests/pty/tmux-image-official.py)。

公开契约事实（1.8.0）：

- `pi.registerToolRenderer((tool, next) => ...)` 可包装内置 `read`；`renderResult` 收到 `context.toolCallId`、`context.showImages`、`context.invalidate()`、行级 `context.state`，只要求返回 `Component`。
- `ToolExecutionComponent` 在 renderer 之后仍按 `result.content` 自动追加原生 `Image`；tmux 下 `getCapabilities().images === null`，所以自动追加不发生。强制 `PI_IMAGE_PROTOCOL=kitty` 时原生上传发生，本轮探针在该条件不发送 DCS。
- TUI 把含 `\x1b_G` 的行当作图片行：跳过宽度校验与行尾 reset，但会按 `r=` 预算保留行、在行变化/全量重绘时发送裸 Kitty 删除。DCS 外层 `\x1bPtmux;` 前缀不影响该判定，因为内部仍含 `\x1b_G`。
- 官方包没有工具组件的 dispose/帧提交钩子；`session_shutdown` 在最后一次 render 之后触发，之后没有可用的组件写入阶段。

探针行为：真实 `read` 返回 16×16 四色 PNG（加 7000 字节 tEXt，base64 9484 字符），展开后用一次 DCS 行提交三个上传分片（首片 `a=t,f=100,q=2,i=66051,m=1`，末片 `m=0`），随后虚拟 placement（`a=p,U=1,q=2,i=66051,c=40,r=20`）和 800 个 U+10EEEE 占位符。首次之后上传行变为空行，普通重绘、resize 与全量重绘不再发送上传；折叠发送 `a=d,d=I,i=66051,q=2`，重新展开重新上传。

| H 项 | 结果 | 证据 |
|---|---|---|
| H1 真实 read 与独立图片行 | PASS（字节） | 两个模式各 3 轮，`render_result` 均为 `kinds=['text','image']`、`showImages=true`、`toolCallId=official-read`；工具结果未被修改。 |
| H2 原生互斥与开关 | PASS（字节） | auto 两模式 `bare_native_uploads=0`；`showImages=false` 与初始 collapsed 均 0 DCS、0 占位符；强制 kitty 时 DCS=0、原生上传 1–2 条。 |
| H3 上传→placement→占位符 | PASS（字节） | auto 每轮 3 个上传分片、1 个 placement、800 占位符，顺序为全部上传<placement<首占位符；重绘/resize 上传数不变；折叠 DCS 删除 1 条；regular 下 TUI 另发 1 条裸删除（tmux 不转发，JSON 单独计数），fullscreen 为 0，重新展开 6 个分片+1 条 DCS 删除+第二次 placement。负例（缺上传、缺 placement、缺末片、交换分片、placement 提前、placement 插在末片前、单块超 4096）全部被验收器拒绝。 |
| H4 生命周期 | PASS（已批准） | 组件 renderer 的退出清理不可行；用 `ctx.ui.setWidget` 捕获公开 `TUI`，`session_shutdown` 中 `tui.terminal.write()` 定向删除。normal quit、SIGTERM、reload、new、switch、history restore 均通过；reload 删除后重传且不重跑 read，new/switch 删除后不上传，history restore 重传且 read=0。SIGTERM 直接写后把 state.deleted 置位，Cleanup 不再重复删除；外层为 1 条解包后的 APC 删除（`wrapped_dcs=0`）。该写入绕过 render/frame、无 ACK；维护者已于 2026-12-07 批准该 best-effort 退出路径。 |
| H5 几何、可见性与 overlay | PASS（字节/布局） | 真实 client 的 `client_cell_width/height=17×44` 可经公开 tmux 变量读取；可见真实窗口的 `image_grid` 用 17×44 算出 52×20，隐藏窗口拒绝发送；隔离 tmux 的合成 client 0×0 时回退 9×18。全屏 overlay 出现后关闭，placeholder 重新出现且无重复上传。真实像素仍属 G0-C。 |

G0-A 结论：Pi 1.8.0 官方包的 H1–H5 均通过字节/生命周期验收；H4 退出清理路径经维护者批准；独立 reviewer 二次复审 PASS。`minOfficialPi=1.8.0` 为当前实测下限，更低版本未验证。**G0-A 通过**；G0-B/C 已在后续章节完成，P1/P2 仍未启动。证据：[regular 3 轮](evidence/tmux-image-official-regular.json)、[fullscreen 3 轮](evidence/tmux-image-official-fullscreen.json)、[真实 tmux regular](evidence/tmux-image-official-tmux.json)、[fullscreen](evidence/tmux-image-official-tmux-fullscreen.json)、[真实客户端隐藏门禁](evidence/tmux-image-official-real-client.json)、[强制几何](evidence/tmux-image-official-real-client-forced.json)、[可见真实窗口](evidence/tmux-image-official-real-client-visible.json)、[退出写入](evidence/tmux-image-official-exit-write.json)、[生命周期](evidence/tmux-image-official-lifecycle.json)。复跑：`python3 tests/pty/tmux-image-official.py --pi-bin "$(command -v pi)" --mode regular --repeat 3`（fullscreen 同）；真实 tmux 用 `python3 tests/pty/tmux-image-official-tmux.py` 与 `python3 tests/pty/tmux-image-official-real-client.py`。PTY 探针只设置 `TMUX` 环境模拟 Pi 的 tmux 能力分支，不启动 tmux server；真实 tmux 探针不启动 Ghostty。


### 真实 tmux 进程、几何与可见性（2026-12-07）

在隔离 tmux 3.8 server + 合成外层 PTY 中，可见单 pane 的 `allow-passthrough=on` 把探针的裸 APC 送达外层：3 个上传分片、1 个 placement、800 个占位符，顺序为上传<placement<占位符，外层 `\x1bPtmux;` 计数为 0，上传 payload 与 fixture base64 完全一致。provider 读到 `windowActive=true`、`session_attached=1`、`client_flags=attached,focused,UTF-8`；合成 client 不提供像素几何，`client_cell_width/height=0×0`，探针回退 pi-tui 默认 9×18。证据：[真实 tmux regular](evidence/tmux-image-official-tmux.json)、[fullscreen](evidence/tmux-image-official-tmux-fullscreen.json)。

隐藏窗口用例：当前真实 client 下新建隐藏窗口运行探针，provider 读到 `client_cell_width/height=17×44`、`windowActive=false`、`session_attached=1`；`visible=false`，没有 `image_grid`。该用例不采集外层字节；隔离 tmux 的隐藏窗口外层上传为 0。证据：[隐藏窗口门禁](evidence/tmux-image-official-real-client.json)、[真实 tmux](evidence/tmux-image-official-tmux.json)。

为验证 17×44 几何确实进入网格计算，探针提供仅测试用的 `PI_TMUX_IMAGE_FORCE_VISIBLE=1`，在隐藏窗口强制走可见分支：`image_grid` 记录 `cellSize={17,44}`、`columns=52`、`rows=20`，但该强制用例不证明 tmux 会为隐藏 pane 转发字节。证据：[强制几何](evidence/tmux-image-official-real-client-forced.json)。

退出清理：两个 PTY 模式各 3 轮的退出用例均无 DCS 删除；真实 tmux 外层退出段同样 `deletes=0`。`session_shutdown` 后 `invalidate()` 确实再次调用 `renderResult`，但 TUI 已停止，Cleanup 组件没有 render 机会。因此组件通道的退出清理本身仍为 BLOCKED；`TUI.terminal.write` 候选路径见下节，字节通过且已获维护者批准，H4 按批准路径判 PASS。


### Overlay 与可见真实窗口（2026-12-07）

隔离 tmux 外层字节：展开后用 `/image-probe-overlay` 打开全屏覆盖层，外层出现 `IMAGE_PROBE_OVERLAY`；Escape 关闭后 placeholder 重新出现，regular 为 840 个、fullscreen 为 760 个，覆盖层期间上传为 0。说明宿主布局与覆盖层没有触发重传。证据：[regular](evidence/tmux-image-official-tmux.json)、[fullscreen](evidence/tmux-image-official-tmux-fullscreen.json)。

当前真实 client（Ghostty + tmux 3.8）中创建一个可见临时窗口并切过去，`windowActive=true`、`client_cell_width/height=17×44`；provider 的 `image_grid` 记录 `cellSize={17,44}`、`columns=52`、`rows=20`、`visible=true`。测试结束切回原窗口并删除临时窗口，未修改 tmux 配置。该用例不采集真实 Ghostty 外层字节；像素级首显仍属于 G0-C。证据：[可见真实窗口](evidence/tmux-image-official-real-client-visible.json)、[退出写入](evidence/tmux-image-official-exit-write.json)、[生命周期](evidence/tmux-image-official-lifecycle.json)。


### 退出清理候选路径（2026-12-07）

仅靠 Component 无解：`session_shutdown` 中 `context.invalidate()` 能重新进入 `renderResult`，但 TUI 已停止，Cleanup 组件没有 render 机会。

改用公开 UI 生命周期：`session_start` 时通过 `ctx.ui.setWidget('image-probe-capture', factory)` 取得公开 `TUI`，工厂返回零行组件；`session_shutdown` 时调用 `tui.terminal.write("\x1bPtmux;...a=d,d=I,i=<id>...\x1b\\")`。正常 quit（Ctrl-C 两次）在真实 tmux 3.8 + 合成外层 PTY 中：

| 模式 | 退出段外层 |
|---|---|
| regular | 1 条定向删除，0 上传/placement |
| fullscreen | 1 条定向删除，另有退出前最后一次 placement/占位符重绘 |

事件顺序为 `session_shutdown(reason=quit, hasTui=true)` → `exit_terminal_write`。删除在 TUI stop 之后发出，仍到达 tmux 外层；没有终端 ACK。该路径属于 direct terminal write，不是 render/frame 提交，只适合“已提交清理”的 best-effort 退出处理，需设计批准后才能进入生产。证据：[regular](evidence/tmux-image-official-exit-write.json)、[fullscreen](evidence/tmux-image-official-exit-write-fullscreen.json)。

SIGTERM 用例：向 pane 的 Pi 子进程发送 SIGTERM，`session_shutdown(reason=quit)` 在 TUI stop 之前触发；外层收到 1 条定向删除、0 上传/placement/占位符。直接写后把 `state.deleted` 置位，`session_shutdown_invalidate` 触发的 Cleanup 不再重复删除。证据：[SIGTERM regular](evidence/tmux-image-official-exit-signal.json)、[fullscreen](evidence/tmux-image-official-exit-signal-fullscreen.json)。


### reload / new / switch / history（2026-12-07）

使用持久化 session 目录、同一离线 provider，PTY 模拟 tmux 能力分支：

| 用例 | 字节结果 | read 次数 |
|---|---|---|
| `/reload` | 旧 ID 删除 1 次，随后 3 个上传分片、2 个 placement、1600 个占位符；删除先于新上传 | 1（未重跑） |
| `/new` | 旧 ID 删除 1 次；删除后无上传、无占位符 | 1 |
| 切到空会话 | 旧 ID 删除 1 次；删除后无上传、无占位符 | 0 |
| 历史恢复 | 3 个上传分片、2 个 placement、840 个占位符；read=0；退出再删除 1 次 | 0 |

`/new` 期间删除前仍有一帧旧图 placement/40 个占位符的重绘；删除后尾部干净。`/reload` 的 2 个 placement/1600 个占位符、history restore 的 2 个 placement/840 个占位符均为跨阶段聚合（旧帧重绘 + 新图/展开帧），删除计数为 DCS 计数，TUI 裸删除另计。历史恢复从 session JSONL 重放图片，不重新执行 read。

证据：[生命周期](evidence/tmux-image-official-lifecycle.json)。

### G0-B 双 pane 外层矩阵（2026-12-07）

B01（regular/fullscreen 各 10 轮，双可见 pane，固定 ID 66051/66052）：

| 组 | 结果 |
|---|---|
| `on` 无诊断 | 10/10 通过：两个 pane 的上传/placement 均到外层 |
| `on` 有 `display-message -d 7000` | 10/10 无 APC，复现旧诊断时序问题 |
| `all` 无诊断/有诊断 | 均 10/10 通过 |

B02（regular/fullscreen 各 20 轮，两个高熵 PNG，交替展开顺序）：外层每轮 14 个上传分片（每图 7 片）、2 个 placement，分片按 ID 连续，未检测到 A 首块/B/A 续块交错；`wrapped_dcs=0`。

证据：[B01 regular](evidence/tmux-image-g0b-b01-regular.json)、[B01 fullscreen](evidence/tmux-image-g0b-b01-fullscreen.json)、[B02 regular](evidence/tmux-image-g0b-b02-regular.json)、[B02 fullscreen](evidence/tmux-image-g0b-b02-fullscreen.json)。

G0-B 的后续补充见下一节；`on` 有诊断失败不作为生产失败，也不以 `all` 作为补救。

### G0-B 补充：off、隐藏 pane、源流、背压、B03（2026-12-07）

- B01 `off`：regular/fullscreen 各 10 轮，外层 APC 均为 0。
- B01 隐藏 pane：`visible=false`，source DCS=0，外层 APC=0。
- B02 源流：regular/fullscreen 各 20 轮，逐图上传 payload 与源流完全一致，无交错。
- B02 背压：256×256 PNG、慢速外层读、regular/fullscreen 各 20 轮；每轮 130 个上传分片、2 个 placement，20/20 观察到背压（最大间隔约 3.0s）。
- B03：真实 read + 合成 `image-order-probe`，两个 ID 66051/66052，2 个 placement、1600 占位符；20 次输入重绘 0 上传；折叠删除两个 ID；重新展开 3200 占位符；退出删除两个 ID。

证据：[B01 regular](evidence/tmux-image-g0b-b01-regular.json)、[B01 fullscreen](evidence/tmux-image-g0b-b01-fullscreen.json)、[B02 regular](evidence/tmux-image-g0b-b02-regular.json)、[B02 fullscreen](evidence/tmux-image-g0b-b02-fullscreen.json)、[B02 背压 regular](evidence/tmux-image-g0b-b02-backpressure-regular.json)、[fullscreen](evidence/tmux-image-g0b-b02-backpressure-fullscreen.json)、[B03](evidence/tmux-image-g0b-b03.json)。

G0-B 的取消/禁用/强制重绘/替换/基线补充见后续结果。

### G0-B 收尾结果（2026-12-07）

- B01：`on` 无诊断 regular/fullscreen 10/10；`off` 10/10 外层 0；隐藏 pane `visible=false`、source DCS=0、outer=0；`on`+诊断 10/10 无 APC，`all` 诊断通过但不作为补救。
- B02：源流匹配 regular/fullscreen 20/20；背压 regular/fullscreen 20/20（256×256 PNG、慢读、最大间隔约 3.0s）；提交前取消（延迟上传窗口内折叠）0 上传，提交后取消完整上传后 1 条定向删除。
- B03：真实 read + 合成工具双 ID；2 placement、1600 占位符；20 次输入重绘 0 上传；折叠删除两 ID；重开 3200 占位符；退出删除两 ID。禁用图 0 上传/占位符；强制重绘 0 上传、2 placement；`/reload` 替换删除 2、重传 6、read 1；正常/禁用结果签名一致。

证据：[B01](evidence/tmux-image-g0b-b01-regular.json)、[B02](evidence/tmux-image-g0b-b02-regular.json)、[B02 背压](evidence/tmux-image-g0b-b02-backpressure-regular.json)、[B02 取消](evidence/tmux-image-g0b-b02-cancel.json)、[B03](evidence/tmux-image-g0b-b03.json)、[B03 补充](evidence/tmux-image-g0b-b03-cases.json)。

G0-B 的取消用例使用 PTY 模拟 tmux 能力分支，B03 payload 基线使用工具结果内容签名；两者已在字节/内容层面通过，但未替代 G0-C 的真实像素。

### G0-C 真实 Ghostty 首显（2026-12-07）

真实 Ghostty 1.4.0 + tmux 3.8，当前可见窗口，临时双 pane：

- 左侧 16×16 四色 PNG，右侧 320×180 多色 PNG。
- regular/fullscreen 各 10 轮；每次展开后等待 2 秒，不 resize/refresh/切焦点。
- 像素采样确认红/绿/蓝/黄与洋红/青均出现；四色象限方向正确（红左上、绿右上、蓝左下、黄右下）。
- 左侧折叠后四色分数 0，右侧图像仍在；重新展开后四色恢复。
- 截图：`docs/evidence/g0c/{regular,fullscreen}-round-*.png`、`-left-collapsed.png`、`-left-reopened.png`。
- 报告：`docs/evidence/g0c/report-regular.json`、`report-fullscreen.json`。

人工目视复核：图像位置在 read 结果下方，比例/方向正确，无裸协议文本、无残影。真实像素验收通过。
