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
