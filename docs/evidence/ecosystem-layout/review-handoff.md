# Review Handoff — Pi Unified UI Layout v3.0

## 目标

- 验证 H0–H4、H5E 的实现与证据是否符合
  `/Users/jackice/dev/src/github.com/jackice/dotfiles/docs/pi-ecosystem-unified-ui-layout-implementation-plan-v3.0.md`。
- 检查是否存在伪 PASS、遗漏的契约、未实现但声称完成的项。
- A07 tmux 图片限制已确认为已知上游问题，由另一任务处理；本轮只接受“直连 Ghostty PASS + tmux 无协议泄漏”的证据，不要求修复 Pi-tui。

## 范围

Files（重点）：

- `pi-ui/src/core/layout.ts`、`src/index.ts`、`package.json`
- `pi-ui/tests/unit/{horizontal-geometry,inset,tool-view-geometry}.test.ts`
- `pi-tool-ui/src/integration/{card-host,renderer-fallback,fallback-group,slot-pair,resolver}.ts`
- `pi-tool-ui/src/renderers/{bash,read,write,diff}.ts`
- `pi-tool-ui/src/index.ts`
- `pi-tool-ui/tests/unit/{card-host,renderer-fallback,fallback-group,slot-pair-decision}.test.ts`
- `pi-tool-ui/tests/pty/card-layout-*.{py,ts}`
- `pi-ask/src/history.ts`、`tests/unit/history.test.mjs`
- `pi-subagents/src/ui/tool-card.ts`、`tests/unit/task-card.test.ts`
- 证据：`pi-tool-ui/docs/evidence/card-layout/`、`pi-tool-ui/docs/evidence/ecosystem-layout/`、`pi-ui/docs/evidence/`

Out of scope：

- Pi-tui 上游 tmux passthrough 修复（另一任务）
- registry 发布与 lockfile 重生成（需用户授权）
- 其余生态消费者的源码改动（只做候选依赖测试）

## 计划依据

- Plan: `/Users/jackice/dev/src/github.com/jackice/dotfiles/docs/pi-ecosystem-unified-ui-layout-implementation-plan-v3.0.md`
- 全局约束：`/Users/jackice/.omp/agent/AGENTS.md`
- 用户补充：`pi-ui` 运行时不得依赖 `pi-tui`。

## 实现摘要

- pi-ui 0.10.2：新增 `resolveHorizontalGeometry`、`RENDER_WIDTH_CAP`、`Inset`，根与 `./core/layout` 导出；无 pi-tui 运行时依赖。
- pi-tool-ui：
  - `card-host`：ShellPlan、outputPad 归一化、共享几何、真实 Pi Box 包装。
  - `fallback-group`：整组 `Box(M,1)`、result 隐藏（兼容内外宽）、padding 拦截、press/click 本地展开切换、requestRender。
  - `slot-pair`：ready/empty/error 决策、fallbackFactory、groupHidden、同键不重试。
  - 五工具迁移到共享策略；删除 `compact-write.ts`。
  - `createSafeFallback` 修复渲染期异常未捕获。
- pi-ask：历史结果用公共 `Inset`。
- pi-subagents：Task 卡移除 `padLines`，用 `Inset`。
- 旧 `hashline-diff` fixture 从 dotfiles 历史恢复，四套兼容测试双宿主 PASS。

## 验证证据

- pi-ui：305 unit + 71 compat + 74 viewport + pack smoke（14 入口）。
- pi-tool-ui：146 unit；typecheck/lint/build；双宿主严格矩阵、并发、A05 owned-fault、A06 click/mouse、A11c export、旧 fixture 四套件 PASS。
- pi-ask：67 unit + 双宿主 PTY；Ask HTML export 双宿主。
- pi-subagents：327 tests + typecheck/build；Task HTML export 双宿主。
- 生态：TODO 35、LSP 165、DAP 107、Approval 130、Prompt 135 PASS。
- A0/A1 性能双宿主 PASS（1.8 P95 -1.0%，RSS +1.34 MiB；1.7 P95 +0.8%，RSS -0.97 MiB）。
- Ghostty 1.4 直连渲染 Pi 图片 PASS（截图像素）；tmux 下 Pi 设计禁用图片，无协议泄漏。
- 未跑/未授权：registry 发布；A07 tmux 图片修复（另一任务）。

## 请重点核查

1. `Inset` 的 cap/缓存/空行/ANSI 语义是否符合计划。
2. fallback-group 的外宽/内宽隐藏、press/click 展开、缓存与 invalidate 是否正确。
3. `resolveShellPlan` 对 edit/hashline/self 的决策是否有隐藏回归。
4. 现有测试是否被弱化或掩盖差异；证据是否与命令一致。
5. `pi-ui` 是否存在任何 pi-tui 运行时导入。
