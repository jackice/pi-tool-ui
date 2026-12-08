# tmux 图片参考实现审计

[OMP PR #5511](https://github.com/can1357/oh-my-pi/pull/5511) 的上游提交为 `d1bcd5812b7d6a8cd3f1adb72eef9a2d393d29ad`，本地合并提交为 `f3a935c3d4`。执行 `git diff f3a935c3d4^1 f3a935c3d4` 可查看原改动。

| 参考位置（合并时） | 可用于下一阶段的证据 |
|---|---|
| `packages/tui/src/kitty-graphics.ts`、`packages/tui/test/kitty-graphics.test.ts` | APC、tmux DCS、虚拟放置、Unicode 占位符及分片字段。 |
| `packages/tui/src/tmux.ts`、`packages/tui/src/terminal-capabilities.ts` | 透传查询与能力判定；Pi 仍需按自身有效设置和目标 pane 判定。 |
| `packages/tui/test/image-budget.test.ts`、`packages/tui/test/image-render.test.ts` | 共享图像预算和宿主绘制相关回归。OMP 在自身 TUI 内掌握绘制和清理顺序。 |

本地 OMP 合并版本根许可证为 MIT，列 Mario Zechner 和 Can Bölük 版权。此次探针按 [Kitty 图形协议](https://sw.kovidgoyal.net/kitty/graphics-protocol/) 构造单格测试指令。后续若直接采用 OMP 代码，在冻结候选文件与版本时复核子目录许可证并随包保留适用版权和许可文本。

## Pi 宿主原型来源与依赖复核（2026-12-02）

- 对照 [OMP PR #5511 的文件清单与 diff](https://github.com/can1357/oh-my-pi/pull/5511/files)，该 PR 修改 `kitty-graphics.ts`、`terminal-capabilities.ts`、`tmux.ts` 及既有测试；当前 Pi 原型新增独立的 `tmux-image-frame.ts`、`tmux-image-capability.ts`、TUI 帧钩子和 `ToolRenderContext.createImagePreview`。本次文件清单和可见 diff 对照未发现直接复制 OMP 文件或代码段；其 DCS/APC、Kitty image ID 和占位符格式按公开 Kitty 协议实现。
- 原型使用 Pi 仓库已有的 `terminal-image.ts` 图像尺寸/像素单元函数；Pi 仓库根 LICENSE 和 `@earendil-works/pi-tui`、`@earendil-works/pi-coding-agent` 包 LICENSE 均为 MIT。相关 package manifests 与 lockfile 在本次原型改动中未变更，无新增运行时依赖。
- OMP 根 LICENSE 为 MIT；截至本次查阅，其版权名单包括 Mario Zechner、Can Bölük 和 Stencil Labs。若后续 cherry-pick 或实质复用 OMP 代码，必须以对应来源 commit 的许可证文本为准，在发布包中保留适用版权和许可通知。

该复核只覆盖当前工作树快照，不构成法律意见。正式候选冻结时仍需审查最终差异、精确来源 commit、导出/打包结果及消费者类型契约。

[pi-tmux-images](https://github.com/alex-furrier/pi-tmux-images) 的公开验证基线为 Pi 0.84.2，其 Ghostty/tmux 演示可作对照。Pi 1.7.0 的工具行内行为以本地探针和实机矩阵为验收证据。

## pi-tmux-images 0.2.0 源码核查

通过 GitHub 读取默认分支的扩展入口、renderer 与 runtime。入口 blob 为 `6ccf227b4665d4ef4c0a46f4800639789048ed42`，renderer 为 `bfaaa84d6338c1c44fa55bd62a3753c5fe48eeb0`，runtime 为 `73949b5f76058afbdbde7a970225a807fde2d822`。

- 自动预览从 `message_end` 准备图片，调用 `appendEntry()` 保存独立预览条目，再由 `registerEntryRenderer()` 展示。当前计划要求在现有工具结果里展示并保持会话写入不变。 [扩展入口](https://github.com/alex-furrier/pi-tmux-images/blob/main/extensions/index.ts)
- 图片组件从 `render(width)` 调用 runtime，runtime 在该路径编码 Base64、通过默认的 `process.stdout.write()` 上传并更新虚拟 placement。该路线可以说明终端协议有先例，仍不符合 G0 关于纯 render 和宿主协调输出的要求。 [renderer](https://github.com/alex-furrier/pi-tmux-images/blob/main/src/renderer.ts) · [runtime](https://github.com/alex-furrier/pi-tmux-images/blob/main/src/runtime.ts)
- runtime 依赖 pi-tui 的 `allocateImageId()`，额外检查的是当前实例中的 ID。单独借用该逻辑不足以证明跨进程、跨 pane 的终端命名空间隔离。 [ID 分配](https://github.com/alex-furrier/pi-tmux-images/blob/main/src/runtime.ts#L38-L69)

## Pi 1.8.0 官方包复测（2026-12-07）

本轮直接使用已安装的 `@earendil-works/pi-coding-agent` 1.8.0 与 `@earendil-works/pi-tui` 1.8.0，不修改发行包。两包 `package.json` 声明 MIT，安装在 `/Users/jackice/.bun/install/global/node_modules/@earendil-works/`；探针只导入公开入口。占位符附加符号表取自 Kitty 图形协议并由 OMP `packages/tui/src/kitty-graphics.ts`（MIT，合并提交 `f3a935c3d4`）核对；探针文件位于 `tests/pty/`，不进入 `files` 发布清单，不新增运行时依赖。
