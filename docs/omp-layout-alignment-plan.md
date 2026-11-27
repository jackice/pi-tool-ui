# Pi Tool UI — OMP 布局对齐、共享渲染与性能回归实施计划 v1.0

- 状态：实施候选基线；L0 可直接开始；其余阶段依赖下述可执行门禁。
- 日期：2026-11-27；文档语言：中文；代码/接口沿用 TypeScript。
- 目标发布：`@jackice/pi-tool-ui` 下一兼容版本（候选 1.2.0）；`@jackice/pi-ui` 下一兼容版本（候选 0.9.0）。候选版本不是已发布事实，发布前检查 registry 与消费者兼容范围。
- 已核对源码：本地 pi-tool-ui 1.1.1、pi-ui 0.8.1、Pi v1.6.0 与 §1.1 所列 OMP commit。PTY 与性能门禁待实测。
- 文档位置建议：pi-tool-ui `docs/omp-layout-alignment-plan.md`；pi-ui 只需落地本计划 §5 的公共接口与测试契约，并在两个仓库记录对端 commit。

## 0. 执行摘要与不可变约束

目标不是重新实现 OMP 的 Presenter Runtime，而是在原生 Pi 上尽量实现 OMP 的每工具布局：Bash 无默认标题、命令与输出在同一框内、耗时置底；Read/Write 路径进入顶部边框；Edit/Hashline 单文件路径与真实增删统计进入顶部边框，多文件保留分文件信息。现有原生工具、审批、压缩、Diff 数据契约、会话记录及模型可见结果必须不变。

**主决策：以现有 pi-ui Panel/ToolCard 为基础扩展公共绘制能力，而非新建框架；pi-tool-ui 管理工具策略、数据适配与双 slot 可见性。** 所有产品工具独立开关、独立验收；失败不拖累已稳定工具，不能用降级路径冒充 OMP 对齐完成。

### 0.1 硬约束

1. 不 fork Pi，不 monkey patch，不访问宿主私有成员；下文阅读宿主私有源码仅用于验证公开契约的实际行为，不授权使用它。
2. 不重新注册或执行原生工具，不修改 tool_call/tool_result hooks、执行参数、Session Entry、审批策略、Shell Compressor 输出。
3. 不依赖 OMP、pi-powerline-footer、旧 hashline-diff；Hashline 可选，无 Hashline 的纯 Pi 环境必须运行四种原生工具。
4. 不引入新的全局事件总线、Presenter Runtime、定时器、后台任务、子进程、全局 ToolCall Map、响应式系统、额外模型请求或 Token。
5. 不重写已通过验证的 Diff 解析和渲染；不强行拆分 CodeFrame 或修改既有公共 API 的含义。
6. 不承诺原生 Pi 未公开提供的退出码、实时计时、最终 shell 展开文本、文件写入字节或媒体生命周期。
7. 不牺牲运行反馈以获得单卡片：未有可用 Result 时至少保留输入或真实诊断；未知、错误和媒体路径允许原生布局。
8. 不把所有工具统一为相同 Header；不新增无消费方的公共组件；不默认开启此前关闭的工具。
9. 正确性、安全性、行为等价先于视觉与性能；性能未达标只允许优化或保持旧布局，不降低安全约束。

### 0.2 范围

- 必做：公共边框标题/分隔线/底部元数据、Bash 单卡片、Read/Write 标题对齐、Edit/Hashline final 去重、缓存与性能回归、原生回退。
- 条件必做：Bash partial 同帧接管；只有 G0-Slot 证明可行时启用，否则采用明确的 final-only 交付级别并标注差异。
- 不做：Eval/CodeMode 执行器、交互式 `!`/`!!` shell、媒体重绘、全量 Hashline 协议重写、重新设计 pi-prompt、TODO、Approval。

## 1. 证据与版本基线

### 1.1 可复现源码

| 来源 | 固定 commit / 版本 | 已核对文件 |
|---|---|---|
| pi-tool-ui | [da75b0142cde70ceb2a7b46dbdbf1c3a93f833cc](https://github.com/jackice/pi-tool-ui/tree/da75b0142cde70ceb2a7b46dbdbf1c3a93f833cc)，package 1.1.1 | package.json、src/index.ts、config.ts、integration/resolver.ts、pi-ui-lazy.ts、renderers/{bash,read,write,diff}.ts、adapters/{bash,read,write,native-edit}.ts |
| pi-ui | [b8e97e5328fb3f0a1adb9bfb0e4f5da40dda6168](https://github.com/jackice/pi-ui/tree/b8e97e5328fb3f0a1adb9bfb0e4f5da40dda6168)，develop，package 0.8.1 | package.json、components/{panel,tool-card,code-block,output-block}.ts、views/{bash,read,write,edit}.ts、core/limits.ts |
| Native Pi | [faac585884ae2c013a6b1400f3e9e77f10b34bac](https://github.com/earendil-works/pi/tree/faac585884ae2c013a6b1400f3e9e77f10b34bac)，v1.6.0 | packages/coding-agent/src/modes/interactive/components/tool-execution.ts（118–183、281–361）；公开 Renderer 类型及 bash/read/write 工具契约沿用已审阅计划并在 L0 本机核对 |
| OMP | 本地同级仓库 `oh-my-pi`，origin `jackice/oh-my-pi`，固定 commit `1263bcd83293946b445e0561fc49a464366f0ead` | `packages/coding-agent/src/ui/tools/{bash,read,write,edit}.tsx`、`packages/coding-agent/src/ui/styles/tools/{bash,read,write,edit,frame}.ts`。Hashline 通过 Edit presenter 的 hashline 模式核对 |

此前 Read/Write 60 项单测、产品 A/B、真实 Agent smoke、1.1.1 发布及生产升级来自用户实施报告；不是本次重新执行的测试证据。L0 必须复跑，不能据此提前关闭门禁。用户本机安装目录、tarball 与远端源码等价性未实测。

### 1.2 本次静态审计发现与处理

| ID | 实际源码事实 | 处理任务 |
|---|---|---|
| F01 | tool-ui 1.1.1 精确依赖 pi-ui 0.8.1；Pi coding-agent peer 1.6.0，tui peer ^1.6.0 | L0/L6 锁定实装版本，保留单一宿主 runtime |
| F02 | pi-ui 已有 ToolCard、Panel、CodeBlock、OutputBlock；四个 View 直接用 Panel；ToolCard 有一项宽度/revision 缓存 | L1 复用现有类，不新建 Frame 框架 |
| F03 | Panel 已有 title/titleRight；无底边嵌入、标题式横向 section divider；现有右侧预算优先 | L1 新增兼容的边框标签和分隔行能力，默认旧行为不变 |
| F04 | Bash factory 只 patch renderResult，showCommand:false；BashView render 每次 new Panel/CodeBlock/OutputBlock，命令未注入 highlighter | L2 接通命令、原有 highlight 开关，稳定组件及缓存 |
| F05 | Read/Write View 路径在正文；ReadView 每次 render 建子组件；WriteView 只有同源同主题高亮缓存，不是跨 partial 增量 lexer | L3 不误称已有增量高亮；保留正确路径并减少重复处理 |
| F06 | Read call 按图片扩展名决定保留；非图片 call 从开始即返回空 Container；真正 image block 在 result 才识别 | L0/L3 补齐未出结果反馈、未知后缀图片与成对回退 |
| F07 | Write call 在 argsComplete 或 !isPartial 时立即返回空 Container，可能在无 result 的等待区间不可见 | L3 修复可见性边界，不改执行状态机 |
| F08 | Diff factory 只消费 final；native error 或无可解析 patch 走原生；hashline 有 self shell，native edit 保持 original shell | L4 保留原有 adapter 与回退；按需增加 call patch |
| F09 | resolver 对工具 patch 字段白名单：bash/edit 仅 result；hashline shell/result；read/write call/result | L2/L4 明确扩充对应 allowlist；不能只实现 renderCall 而忘记 resolver |
| F10 | Pi updateDisplay 先 call 再 result；两者共享 state，lastComponent 分别独立；invalidate 会立即 updateDisplay 并 requestRender | L0/L2 同帧协调；禁止 render 中递归 invalidate |
| F11 | default shell 的 Box 应用 outputPad；self shell 的具体实际宽度需探针；原生 MouseRegion 包裹 slot | L0 验证宽度/零行/点击，L1 一次扣减 |
| F12 | Bash/Read 缓存用 theme identity，Write 用单个 text 色样作为外层 key、内部 themeRevision 序列化颜色；args/content/details 依赖引用相等 | L0/L5 验证主题原地变化及输入身份；不盲信引用，不逐帧全量 hash |
| F13 | 现有 limits：1 MiB、20,000 行；CodeBlock 有 256 KiB / 10,000 行高亮上限，expanded 只高亮前 200 行；OutputBlock 先布局再取尾 | L1/L5 维护安全上限，减少无效布局，真实标注 cap |
| F14 | WriteView 先 takeLines(head,20,000) 再 tail，超限可能不是实际尾部；CodeBlock 对所选 tail 高亮，不具备跨前缀语法状态证明 | L3/L5 超限保留真实尾部或明确标注非真实尾，缺上下文用纯文本 |
| F15 | adaptBash 把 context.cwd 标为 execution；该值来自 ToolExecutionComponent 的 cwd，不能证明最终 spawn cwd | L2 标为 session/tool context cwd 或不显示，默认 showCwd:false 不变 |
| F16 | adaptRead 用首行锚点形状正则识别 Hashline、用末行正则识别续读提示；hideHashAnchors 配置未在当前 read renderer 传入 | L3 不扩大推断范围；保留原始文本、可信来源不足则不去重/不承诺隐藏 anchor |
| F17 | OMP Bash 无默认标题、输入与输出共框。Read/Write 路径入顶边。Edit 单文件路径与统计入顶边，多文件终端结果逐文件绘制 | L0-10 固定源码证据及差异，L2–L4 按 §2 的 Pi 规则验收 |

F06/F07 是从源码可见的潜在空窗，不代表已观察到生产故障；用真实 PTY 判断是否发生。F12/F14 是性能或显示正确性风险，禁止未经测量扩大优化范围。

### 1.3 L0 必做的本机验证

记录 `pi --version`、Node/Bun 版本、OS/架构、终端/字体/主题、settings、Pi 实际加载目录、两个包的 resolved version/integrity、源码 SHA 和 lockfile。`npm view @jackice/pi-ui versions --json` 与 `npm view @jackice/pi-tool-ui versions --json` 只在发布相关阶段联网；离线探针不得依赖 registry。优先使用本地已安装包或 `npm pack` 的锁定产物；不要更改生产 Agent 目录。

## 2. 目标视觉与精确布局规则

以下 fixture 展示计划在 Pi 上交付的效果。L0-10 另存固定 OMP 参考及逐项差异。行预算只约束自定义正常文本路径；原生图片、错误回退、窄宽 fallback 不要求单卡片。终端宽度以 cell 为单位。

### 2.1 Bash

```text
╭──────────────────────────────────────────╮
│ $ pnpm test && pnpm typecheck             │
├─ Output ────────────────────────────────┤
│ Test Files 12 passed                     │
│ Tests      128 passed                     │
╰─────────────────────────────── ✓ · 2.8s ─╯
```

- 顶部默认无标题；仅真实可用的 intent 才允许展示，首版原生 args 无可信 intent 时不生成；不添加模型请求。
- Command 为工具调用参数，不宣称是最终 shell 展开命令；首行 `$ `，续行按前缀列对齐；多行不扁平化。使用原生 Bash 语法高亮能力（受现有 `command.highlight` 控制），不可用/超限则纯文本。
- Output 有非空内容、诊断或截断/路径提示时才出现；横线分隔嵌入 `Output`；无输出成功或运行时只保留命令和状态。此为 Pi 的紧凑布局规则，OMP 的普通空结果仍可能绘制 Output 分隔线。
- 底部显示可信状态和可用 final durationMs。OMP 支持实时计时，Pi 布局只显示可信 final 耗时。没有可靠 exitCode/timedOut/cancelled 就不展示具体值；原生错误文本保持。
- 折叠命令头部最多 6 视觉行，输出尾部最多 12 视觉行（沿用用户配置 1–100）；提示行额外最多 1 行/区，截断/错误诊断不算代码预览。展开遵循原生 expanded，但安全上限始终生效。
- 处理中用 accent 边框，状态字样按 §4.3 的证据选择；成功默认中性边框、底部成功标志；失败用 error 边框/文字，不能仅靠颜色。
- 不默认显示 cwd；若用户启用，只有公开证明实际执行目录才标 execution，否则标 `cwd (context)`；不显示 env 内容。

### 2.2 Read

```text
╭─ Read: src/index.ts · 21–24 ─────────────╮
│  21  export function render() {           │
│  22    return renderCard();               │
│  23  }                                    │
│  24                                       │
╰──────────────────────────────────────────╯
```

- 标题为 Read + 可选文件图标 + 路径 + 可信实际范围。OMP 会将 selector 或请求 offset/limit 加入显示路径。Pi 须验证正文边界与起始行后，才能从连续行号推导实际范围。adapter 仅据末行正则生成的行号不足以证明边界。证据不足时保留标为 `requested` 的请求范围或省略范围。
- 路径不再重复作为正文装饰。Hashline raw fallback 仍保留完整 `[file#TAG]` 和原始正文；只在协议来源与路径匹配已证明时省略重复标题路径，标题用 `Read`（可加 `Hashline` 标识但非必需）。对仅正则匹配的未知文本不得移除/重写首行；允许标题中的请求路径和真实源代码内容同时出现，不算 UI 重复。
- 普通文本/代码/Markdown source 继续 CodeBlock；行号策略与 1.1.1 等价，来源不明的诊断不加伪造行号。头部 12 逻辑行、24 视觉行；沿用用户配置。
- 真实 image/mixed/未知非文本 block、图片提示或未确认的媒体状态：原生 call + 原生 result，宿主负责媒体生命周期。图片扩展名只是预判，最终 block 权威；不要自行创建媒体组件、读文件或重复图像。
- 截断、续读、错误提示继续显示；即使文本恰好匹配续读格式也不得丢弃正文。优先结构化边界；无法区分时保留原始行，不宣称确定范围。

### 2.3 Write

```text
╭─ Write: test.html · 11 lines ────────────╮
│   1  <!doctype html>                      │
│   2  <html lang="zh-CN">                   │
│   …  more lines                           │
╰──────────────────────────────────────────╯
```

- 路径进顶部边框，可信行数在 final 成功时显示，与 OMP 的展示阶段一致。内容来自 args.content，仅代表生成/请求写入内容，final result 确认工具成功或失败，不读取磁盘验证，不伪造写入结果。
- 参数未完成：tail 12 逻辑行、18 视觉行、`streaming`；完成但无结果：继续显示已有预览（保持 tail），标为处理中，预览持续可见；final 成功：head 6 逻辑行、18 视觉行；失败：保留真实诊断，expanded 时可以展示请求内容并标注。
- 行数遵循现有 CRLF 归一化：空串 0；末尾 LF 不计虚拟空行；中间空行计入。超限导致计数不可确定时省略或标 `at least`，不得把采样行数说成总数。
- 折叠尾部应为当前可用真实尾部；如果上游/UI cap 只保留了前缀，明确标注安全上限，不宣称真实尾部。

### 2.4 Edit / Hashline

```text
╭─ Edit: src/index.ts · +4 −2 ─────────────╮
│   21  function render() {                 │
│ − 22    return render(state);             │
│ + 22    return renderCard(state);         │
│   23  }                                   │
╰──────────────────────────────────────────╯
```

- 单文件、可信 model：标题含工具名称、路径（rename 源→目标）、真实增删统计；状态/耗时仅在可信且有空间时展示。优先复用已有 CodeFrame，不重新解析 diff。移动标题后删除对应重复 fileStatusLine 仅限其信息已完整迁移；operation、warning、error、not_written、truncated 不得丢失。
- 多文件 Hashline：标题 `Hashline · N files`（真实文件数），正文保留每个文件独立 StatusLine、路径、操作、状态、统计、Diff；不把多文件路径拼成一个超长标题，不计算不可信全局增删总量。OMP 的 Hashline 使用 Edit presenter，多文件终端结果逐文件堆叠卡片。Pi 保留单外框内的分文件区块，作为已登记的布局差异。OMP 无 diff、无诊断的纯删除或移动可显示为单行，Pi 按 adapter 的可信覆盖能力选择布局或原生回退。
- 原生 Edit error/未知 patch/noop 依照现有适配能力回退；Hashline 部分成功/未写入继续使用实际结构化 model，不因一个文件成功显示整体成功。
- 保留现有 maxFiles/maxHunks/maxLines、折叠和 expanded；警告/错误诊断与原有显示等价，不擅自重写业务数据。
- 参数生成、待执行和无结果：原生 call 保留路径/输入反馈；final 完整自定义卡片接管才隐藏；首版不强制 partial Diff 接管。

### 2.5 共同行为

- 所有卡片圆角、透明/背景继承原生主题，不强制 Tokyo Night 颜色；status tone 与 border tone 分离；success 默认中性框，running/accent、error、warning 使用相应主题色，legacy 维持原样。
- 文件图标为可选呈现，优先复用当前已有图标映射；没有可信图标表或终端支持时省略，不增加依赖。ASCII/不支持字形时安全回退，不能影响宽度。
- Header/Foot 优先级：保留工具名称/重要状态，其次文件名或命令标识，再路径目录、统计、耗时、图标。路径中间裁切保留 basename；不足以同时展示时优先去低优先级字段；必要的路径/诊断移入正文一次，避免完全丢失。超窄宽采用旧布局或安全文本。
- 折叠提示使用公开 context.keyHint（真实可用时）或现有原生提示，不硬编码某个用户快捷键；不新增快捷键。
- 所有 UI 文本控制字符安全过滤；不可见文本、全空输出、未知字段不得使卡片消失。真实 error 必须有可见诊断或明确失败标识。

## 3. 架构与文件所有权

```text
Native Pi tools + Approval/Shell Compressor/Hashline (unchanged)
        │ final/partial args + result + public render context
        ▼
pi-tool-ui: adapters → per-call pair state → call/result wrappers
        │ immutable presentation props / width / theme
        ▼
pi-ui: existing Views → ToolCard / Panel → CodeBlock / OutputBlock / CodeFrame
        │ pure cell-width / safe ANSI / layout / bounded memoization
        ▼
Native Pi TUI
```

### 3.1 修改文件（以实际源码为准，不移动稳定路径）

| 仓库 | 文件 | 职责 |
|---|---|---|
| pi-ui | src/components/panel.ts、src/core/layout.ts | 公共 frame geometry、边框标签、横向分区、底边标签 |
| pi-ui | src/components/tool-card.ts | 兼容扩展：可选标题、底部状态、分区；统一调用 Panel |
| pi-ui | src/views/{bash,read,write,edit}.ts | 各自布局 policy；稳定子组件、必要缓存 |
| pi-ui | src/components/{code-block,output-block}.ts、src/core/limits.ts | 仅有实测/正确性需要时优化，保持现有上限与 API |
| pi-ui | src/core/ansi.ts 或现有布局模块 | 复用 middleTruncate、安全 ANSI；不新增第二套 width |
| pi-tool-ui | src/integration/resolver.ts | 允许精确字段 patch、保留下游 renderer |
| pi-tool-ui | src/renderers/{bash,read,write,diff}.ts | 数据适配、双 slot 可见性、缓存与 native fallback |
| pi-tool-ui | src/integration/slot-pair.ts（建议新增一个小模块） | 仅在多个工具共用后抽取；无事件、无全局缓存 |
| pi-tool-ui | src/adapters/bash.ts | 修正 cwd/状态/非文本处理，不修改原生执行 |
| pi-tool-ui | src/config.ts、src/index.ts | 启动时配置/依赖注入/独立开关；不引入新命令框架 |
| 两仓库 | tests、docs、bench | 真实 fixture、PTY、基线、性能、安全和发布证据 |

pi-ui 中的 `BashViewModel` 等既有类型保持导出，不为了分层迁移现有接口；数据归一化继续由 pi-tool-ui 负责。Hashline adapter 现有 `@jackice/pi-ui/diff` 可继续使用，不移动协议解析以免破坏消费者。

## 4. Pi 双 slot 契约（核心实施规则）

### 4.1 已知宿主顺序

Pi v1.6.0 `tool-execution.ts` 118–183、281–361：

- `getRenderContext()` 提供共享 `state`、每 slot 独立 `lastComponent`、args/argsComplete/executionStarted/isPartial/expanded/showImages/isError/durationMs/outputPad。
- `isError` 初始默认 false，不能据此判成功；`durationMs` 仅 final 可用。
- `updateDisplay()` 清理并重建 render container 的 children；先 callRenderer，再在已有 result 时 resultRenderer。每个 slot 被 MouseRegion 包裹。
- `invalidate()` 会立即重建 display 并请求刷新；不得在 renderer 回调/Component.render 中调用它实现互相通知，否则递归或多余刷新。
- `updateArgs()` 由宿主合并到下次 render；不要再创建自己的定时器。

### 4.2 可执行的同帧计划（方案 A，优先）

不让 call 回调读取“上一次 result 是否完成”来决定隐藏。每次宿主 `renderCall` 建立本轮 plan 对象（epoch），返回绑定本轮的轻量 CallGate；`renderResult` 只提交到同一个本轮 plan，返回独立 ResultGate。两个 slot 从不返回同一 Component 实例。Gate 可以复用自身实例，仅当 L0 证明宿主不会持有旧实例进行异步 render；否则每轮轻量 wrapper，重内容 View 按调用复用。epoch 对象仅保留当前一份，不建历史列表。

以下是实现契约示意，不是替代 SDK 类型：

```ts
type PairMode = 'call-only' | 'paired-native' | 'result-card' | 'split';
interface PairPlan {
  readonly epoch: number;
  mode: PairMode;
  call: Renderable;              // 已准备的正常输入或原生 fallback
  result?: Renderable;           // 自定义或原生结果
  safeCombinedFallback?: Renderable; // 安全、含输入和真实诊断的文本
  prepared?: { width: number; rows: readonly string[]; ok: boolean };
}
```

规则：

1. call 回调构建或复用可见输入，设 `mode=call-only`，清本轮 result/coverage。共享状态使用 SDK `context.state` 中的私有 Symbol。缺少 args 或路径时显示工具名和待处理状态。Bash 自定义路径使用安全输入预览，原生路径按 §9.4 保留原生 call/result 生命周期。
2. result 回调依据当前 `result.content/details`、`options.isPartial` 与 context，验证数据覆盖、媒体、适配是否成功；未知/媒体/不完整则提交 `paired-native`，调用原生 result 并让 call 回退为原生；若原生 call 构造失败则使用验证过的安全输入文本。有副作用的原生 renderer 只在已选原生路径的宿主 callback 阶段调用。正常自定义路径为 render-time 失败准备有界安全文本。只有已证明无副作用的原生 renderer 才可提前准备，详见 §9.4。
3. 自定义 Result 必须覆盖需要保留的命令/路径、输出/诊断与必要元数据。只有该条件和支持阶段同时满足才提交 `result-card`。对象创建成功不是布局已成功的证明。
4. 方案 A 的关键：CallGate.render(width) 在 `result-card` 下调用纯 `prepareResult(width)`（最多一次每个有效布局 key），预先渲染 result rows 并校验宽度/非空/安全；成功时 Call 返回共享 EMPTY_ROWS，ResultGate.render(width) 返回同一份已准备行，不再次计算。失败时同帧保留可见 Call，ResultGate 使用已准备的原生结果或安全 output-only 诊断。仅在 Call 已隐藏且同帧无法恢复时使用 combined fallback。如果 result 先被 render，ResultGate 同样使用同一个 prepare 函数；但只有 L0 证明实际调用顺序、宽度一致和 paired fallback 可见性才启用方案 A。不得借此从一个 slot 调用另一个 slot 的 host callback。
5. 正常 `call-only` 返回输入；没有 result 时 ResultGate 不存在。`split` 用于 partial 接管不受支持时：call 保留，result 仅渲染输出/诊断（不含重复命令），final 才接管。`paired-native` 结果语义和媒体由原生负责；不把 `split` 或 native 伪称单卡片。
6. 同一 epoch 内 `prepare` 必须是同步、无 I/O、无 invalidate 的纯派生计算，使用当前 width/theme/config。若宽度不一致、宿主有交错 render、call 先渲染后 result 仍未提交、结果不能保证安全回退，G0-Slot 不通过：停止该阶段 A 路径，按 §4.4 降级，不使用跨帧猜测。
7. 对 render-time 异常：优先在隐藏 call 前 preflight；若发生不可预测的第二次 render/媒体变化，ResultGate 自身仍必须有包含必要输入、原始安全结果/错误的 compact fallback，不得返回空行造成信息丢失。原生组件异常按 Pi 既有机制处理；不能保证原生 fallback 在 self shell 下完全等价时保持 original shell，或启动时禁用该工具自定义 renderer。
8. 结果准备后的同宽度热渲染复用已生成行；Resize 重新准备一次；原生 MouseRegion 与点击展开保持，零行 call 不应创建可点击幽灵区域。

### 4.3 状态矩阵（以每次真实 result callback 为证据，不根据时间猜测）

| 输入/事件 | Bash | Read/Write | Edit/Hashline |
|---|---|---|---|
| 参数生成、无结果 | call | call；Write tail | 原生 call |
| argsComplete、无结果 | call | call；Write tail/pending | 原生 call |
| `executionStarted` 后无结果，含审批等待和静默执行 | call + 处理中 | call + 处理中，Write 保留 tail | 原生 call |
| 支持的 partial | result-card 或 split（L0 决定） | 保留已支持预览，若无可信 partial 则 call/split | 原生 call/result |
| final 文本且覆盖充分 | result-card | result-card | result-card（仅已解析可信 diff） |
| final error/denied/cancelled | 完整安全诊断卡片或 paired-native | 同；保留图片路径 | paired-native 或现有可信 error/partial model |
| 图片/mixed/未知非文本 | paired-native | paired-native | paired-native |
| 结果缺失/不支持/宽度过窄/异常 | call 或 paired-native | 同 | 同 |
| 历史回放 | final 依据真实历史 context/结果，不补造耗时 | 同 | 同 |

Pi 1.6.0 在 `prepareToolCall` 和审批 hook 前发出 `tool_execution_start`。对应标志只表明调用已进入处理流程。收到能证明实际执行的 partial 后才可显示正在执行。

正常一次调用在第一次成功接管时从 call→result；后续 partial/final 不来回切换。异常或媒体回退为显式例外，必须记录测试。final 后迟到 partial 是否可能由宿主发出在 L0 验证；如有，不能用旧派生缓存吞掉真实宿主最终结果，保持 final 优先并在新 epoch/新调用时正确重置。

### 4.4 确定性降级路线（不是实现者自由选择）

- A：同帧 Gate + preflight，通过 G0-Slot 后用于相应工具。
- B：若 partial 失败但 final 可证明安全，采用 split partial + final-only；必须通过 final 首次显示、历史回放、失败回退、媒体及 resize 测试。记录支持矩阵，不能宣布运行中完全对齐 OMP。
- C：如果 final 安全切换也无法通过，维持 1.1.1 的布局或原生 renderer（原生媒体始终走 native），关闭该工具 alignment feature；其他工具可独立继续。
- 不允许以新增 timer、调用 invalidate 递归补帧、重写宿主/私有字段、把两个 slot 强行挂同一组件等方式强制通过。

### 4.5 Resolver / 所有权 / shell

- `next()` 调用一次，未启用/未知工具/无 original 直接返回；不得假设 `next()` 能识别 renderer owner。用 `Object.hasOwn` 或等价 own-key 检查，防止继承属性误命中。保持字段白名单，仅对已验收的 bash/edit/hashline 加入 renderCall，必要时另行审阅 renderShell；read/write 既有 allowlist 保留。
- shell 在工具行构造时选定，slot 回退只切换内容。bash/read/write/native edit 优先继承 original，hashline 维持现有 self。default Box 会继续绘制外层背景和上下 padding，G0 须确认其符合该工具的视觉验收。选 self 时，原生 callback 仍在 self 内绘制，须验证两条路径的背景、padding、点击和媒体行为。无可接受组合时按 §4.4 降级。
- Slot wrapper 保留原生 callback 需要的真实 lastComponent 语义；若代理包装后 original 需要自己的 lastComponent，保存每 slot 原生实例引用，并通过公开 context 的副本仅替换 lastComponent；不得改变 args/state/flags/工具结果。具体可调用性由真实 SDK compile/PTY 验证，失败则不接管。
- 原生 fallback 组件及缓存由本轮/本调用持有；不向原生组件注入业务字段，不调用未经公开声明的 dispose。未知 native renderer owner 的场景不主动替换；通过实际配置/安装清单确保只有一个 Tool UI owner（现有 hashline-diff 目录检查仍保留，但不声称能发现任意安装位置）。
- RPC/print/headless 保持原生执行；不新增 UI 前置条件。

## 5. pi-ui 公共能力设计（兼容增量）

### 5.1 选择 Panel 为唯一边框绘制层

现有 Panel 已提供宽度/边框/缓存/child render。保留 `PanelProps.title/titleRight/children`、`ToolCardProps.title/status/meta/sections` 与现有默认行为；不创建第二个 `FramePainter` 类或改动所有消费者。新增能力可在 Panel 内部以小型纯函数实现，然后 ToolCard/Views 消费。`ToolCard` 目前未被这些 View 直接使用，不应强行先迁移全部旧 View；新布局可以直接走增强 Panel，若 ToolCard 已可表达完全同等布局再复用它。

新增 API 以 additive 方式冻结（命名经 L0 API 审查可采用既有等价命名，语义不可漂移）：

```ts
interface FrameLabelPart {
  text: string;           // 原始纯文本；内部 sanitize，不接受任意 ANSI
  tone?: Tone;
  priority?: number;      // 缺省 0，高值优先保留
  truncate?: 'end' | 'middle' | 'drop';
}
interface FrameSection {
  label?: string;        // 有 label 的非空 section 才绘制横线
  children: readonly Renderable[];
}
interface PanelFrameOptions {
  header?: readonly FrameLabelPart[];
  headerRight?: readonly FrameLabelPart[];
  footer?: readonly FrameLabelPart[];
  footerAlign?: 'left' | 'right';
  sections?: readonly FrameSection[];
  borderTone?: Tone;
}
```

- `PanelProps.frame?: PanelFrameOptions` 可选；未传走旧路径，旧快照逐行等价。frame 提供 header 时优先于旧 title；空数组显式无标题，未定义沿用旧 title。headerRight 同理。sections 存在时替代 children（不得两份输出），未定义保留原 children；调用方 children 可传 `[]` 以符合旧类型。footer 缺省无标签。所有新字段不必一次暴露为公共 exports：仅公开现有 View/ToolCard 确有消费的接口；内部实现细节不导出。
- `ToolCardProps` 保持必需 `title:string` 兼容；可选 `showHeader?: boolean`（默认 true）、`frame?: PanelFrameOptions` 或等价扩展；status/meta 继续旧默认，alignment 模式由 View 指定 header/footer 内容，不重新定义 ToolStatus。
- View config 增加可选 `layout?: 'legacy'|'omp'`（默认 legacy，保护其他 pi-ui 消费者），Bash 可选 highlighter/language 相关配置复用 CodeBlock；不拆公共 CodeFrame diff 契约。
- Header/footer labels 在分配后再主题着色；禁止将已着色 ANSI 字符串传给会 `sanitizeLine` 的 title/titleRight 造成色彩/控制码误处理。structured label 只接受 plain text，内部安全着色。`Tone` 必须使用现有合法值。
- path label 使用现有 `middleTruncate`/`displayWidth`；路径相对化仅可使用调用方已知 cwd/home，无 FS 查询，不将相对路径解析为实际路径。
- 分隔线由 Panel 在 section 之间绘制，利用左右边框连接符；第一个 section 若无 label 直接内容；若只有一个 Output 且无 command（不正常或 legacy）允许普通标题。空 section 无空白 spacer/分隔线。底边标签嵌入 horizontal，不增加额外正文行。
- 现有旧版 ToolCard `sections.rows` 支持保持；新增路径使用 Renderable 子组件直接得到 inner width，而不是让每个 View 先猜宽度再交给 Panel 二次裁切。通用组件不判断工具类型、结果或审批。

### 5.2 宽度预算与回退

设宿主传给 slot 的宽度 W，`W_eff` 为真正传入 Panel 的宽度：default shell 已经由 Box 扣 pad 的情况下 `W_eff=W`；self shell 若 L0 确认 W 包含两侧 outputPad，则 `W_eff=max(0,W-2*outputPad)` 并由接入层在外层补齐一次。禁止两层都扣 pad。具体等式记录到 compatibility.md 并由 W=1/2/40/80、pad=0/1/3 真实验证。

Panel 内 `B=2`（rounded border），`P=min(requestedPaddingX, floor(max(0,W_eff-B)/2))`，`inner=W_eff-B-2P`。若 inner<1，alignment 模式降级 borderless（P=0），width=0 返回零行；正常文本有可用宽度时必须有可见内容。边框标签预算为 W_eff-2，不等于 inner；装饰符、空格、分隔符均纳入预算。所有行校验 `displayWidth(row) <= W_eff`；绝不按 JS `.length` 裁切；不会把 ESC/宽字形切一半。窄宽无法保留关键输入/诊断时使用 safe text/native fallback。旧 Panel 的极窄行为不全局更改。

内容组件负责语义换行与折叠；Panel 最后一层仅 pad 和安全裁切检查，不重新高亮、全量重排或改变预览计数。安全 sanitizer 复用现有实现，不用“已安全”标志绕过可信边界。测试中必须验证双宽字符、组合符、ZWJ、Nerd Font、制表、CRLF、SGR reset、OSC/DCS、长路径及空 label。

### 5.3 公共能力边界

| 放在 pi-ui | 留在 pi-tool-ui |
|---|---|
| Panel/ToolCard frame、CodeBlock、OutputBlock、CodeFrame、宽度/ANSI、预览、路径裁切、轻量 memoization | 原生 SDK 调用、配置、tool state、call/result 切换、原生 fallback、Hashline/压缩适配、实际命令/路径/结果覆盖判断 |

不新建 `RunBox`、`RunInput`、`RunOutput`、`PathLabel` 类、Preview framework、render-core 包；确需复用时提取现有文件中的小函数。先用现有 `Panel` 缓存，只有性能基线证明必要才扩展缓存层；不得对所有 View 推行无效统一。

## 6. 性能与资源策略（代码实现合同）

### 6.1 实际风险与最小优化

当前 Bash/Read 每次 View.render 都 new 子组件/Panel；Write 即使高亮缓存命中仍重建布局，流式 factory 每次新快照新 View；Edit 已持有 Panel。优先修复重复创建：Bash/Read/Write 的 View 内保留最近一个实际 frame/children，setProps/setTheme 只在相关输入变化时失效；保持 Edit 的 existing panel。不要将现有有效缓存换成复杂的多级管理器。

推荐每调用只持有当前派生内容和最近一个布局/最终 frame，复用已有 Panel 单项缓存。最多两个活跃 slot 的轻量 wrapper；接管后释放 streaming call 的高亮/布局缓存，只保留 fallback 所需输入引用/安全文本。宿主拥有原始 args/result，不复制所有历史正文。禁止全局 ToolCall cache、无限 width Map、保留全部 partial 快照。

### 6.2 Cache key 与失效

| 层 | 依赖 | 不应因何失效 |
|---|---|---|
| 数据归一化 | 当前 tool args/result/可信 details、isPartial/isError/argsComplete、必要上下文；由已验证事件/内容版本驱动 | width、expanded、边框元数据 |
| 高亮/安全文本 | 内容、language、highlight/ansi 配置、真实 theme revision；安全内容不变则复用 | width、duration、status |
| 内容布局 | 上述内容 revision、inner width、expanded、预览/行号配置 | 仅 footer duration/状态改变 |
| Frame | 布局 revision、frame width、outputPad 已处理后的几何、header/footer/status、theme/config revision、slot mode/epoch（仅 pair decision） | 相同输入重复 render |

- 不以对象身份单独证明内容未变；L0 检查 Pi 是否创建新 args/content/details 或原地 mutate。对于不可证明的可变数据，renderer callback 每次重新验证必要字段；纯 render 热路径复用已冻结 snapshot。大文本在输入边界比较或 revision 更新，不每帧 `JSON.stringify` 全 result 或做 hash。Config 在解析/启动时固定 revision，替代现有每 callback stringify；不强制改配置热更新机制。
- `theme` identity 或单个 `fg('text','x')` 不能证明所有颜色未变。验证 Pi 主题事件/公开 Theme 内容变更；如果无独立 revision，沿用公开的稳定主题内容指纹，在 callback 边界计算一次并复用，覆盖 Write 现有 `writeThemeRevision` 的全颜色需求及其他 View。不得只看一个色样；不得每次 row render 序列化主题。Theme change 失效已着色缓存；仅纯文本解析可复用。若公开机制无法可靠发现，保持宿主 invalidate 触发的正确性优先，并测量开销。
- `durationMs` 缺失不加本地 clock；状态变化仅重绘必要 frame。expanded/theme/resize 时最终行不能保留旧布局；隐藏 call 的热 render 只做常数决策和已缓存准备，不再高亮或布局 call。首次准备 result 可以在 call gate 中发生，此成本计入 result，不能在 benchmark 中漏算。
- 每项缓存上限初始目标：最多一个 width layout，一个内容样式快照，一个 frame；派生缓存估算预算每调用 256 KiB（UTF-16 字符串长度×2 加数组项估算开销，仅为可执行保留策略而非真实 heap 字节）；超过预算可一次性返回行但不长期缓存，优先保留小型折叠结果，清理大 expanded 缓存。原始宿主数据不计入派生预算但不得复制。为避免历史 1,000 调用累积，额外测量真实 retained heap；若大幅增长，先减小每调用保留量或只缓存最近的折叠行，禁止默认新增全局 LRU。

### 6.3 Bash Output / Command

- 原生 partial 是当前可见结果快照，依据实际探针确认；不盲目拼接；final Shell Compressor 处理后的最终 result 权威，不能从旧 partial/完整输出文件恢复被压缩/截断内容。
- 先优化稳定热 render 和重复组件创建。折叠 OutputBlock 的进一步优化：有界扫描安全输入并用长度为 K 的 ring buffer 保留最后 K 个视觉行；不分配所有视觉行再 slice。ANSI 状态必须正确处理，若采用当前按行 sanitize 的行为则保持该行为；不在未验证状态的 ANSI 字节中间切片。允许 O(N) 扫描以获得正确尾部，不承诺 O(K) CPU；超长单行应有界 wrap 或按现有上限安全降级，不能在 wrap 内先生成无限数组。
- 维持 `UI_MAX_BYTES=1 MiB`、`UI_MAX_LINES=20,000` 上限（原始执行数据不受 UI cap 影响）；若现有 head cap 使尾部不可知，标 `UI safety limit — available result not fully shown`，不称为真正末尾。原生 truncation、UI collapse、UI safety cap 三者独立；不造精确 hidden count。展开仍受 cap，不读 fullOutputPath。
- 命令多行拆分保留行义与 continuation；禁止把 `$` 前缀混入实际命令或高亮原始语义（先高亮源文本，再添加显示前缀）；`command.highlight` 真实生效，使用已注入 Pi 公共 highlighter，失败纯文本。

### 6.4 Write / Read / Diff

- Write：现有缓存是 exact-source/语言/主题的单项缓存，而非跨快照增量高亮。不要宣称已有 lexer 增量能力。对每个 partial 优先选取有界真实尾部；若没有跨行 lexer 上下文，可纯文本展示 tail，或者使用经测试等价的公开高亮能力；final head 高亮与完整前缀一致。跨行注释/字符串/HTML 等 fixture 比较；不因追求颜色错误显示源代码。非 append（替换、缩短、CRLF 变化）重新验证；不保存旧快照集合。避免每次对全部巨大字符串 encode/split，多用受限扫描；若要求完整行数，可在 callback 边界有界扫描或省略未知值。
- Read：adapter 只在真实输入变化时执行；Hashline raw fallback 继续保留，不因 header/resize 再解析；普通文本高亮可复用；Markdown 不新增引擎。
- Edit/Hashline：只移动标题与可见性，保留原有解析与 hunk/highlight cache；单/多文件 model 不重建事实。若数据显示错误，只修复明确证据支持的显示问题，不修改 patch engine。

### 6.5 性能基线、方法和硬门禁

三组独立 `PI_CODING_AGENT_DIR`：A 原生 Pi（同执行/审批/压缩扩展，关闭 Tool UI），B 当前 tool-ui 1.1.1 + pi-ui 0.8.1，C candidate；固定同机、Node/Bun、主题、terminal width、配置、fixtures。若测试公共组件，另设 B-ui/C-ui 纯组件基线。OMP 只做视觉参考，不以不同执行引擎的耗时作为门禁。使用本地确定性 provider 与真实无害工具调用，不发起收费模型请求；所有测试记录实际命令、版本、CPU/OS、warmup、样本及原始数据。禁止拿合成组件结果冒充真实 PTY。

- 冷启动各组 ≥20 次，交替顺序；热路径每场景预热 20 次后 ≥100 次，至少 3 轮，取各轮分位数并报告中位数；PTY input-to-visible latency ≥100 次/场景，使用相同事件注入；GC/CPU 热环境记录，异常值规则提前固定（不任意剔除慢样本）。
- P95 使用 nearest-rank（排序后第 ceil(0.95*n) 项）；启动/RSS 使用 median；时钟 monotonic。组件 first render 从 adapter 输入更新到最终行（含 pair preflight）完整计时；cached render 固定 args/result revision、theme/config、width、pad、expanded、status/duration，至少保证真实布局缓存命中；单独报告 callback update、纯 render、宿主 redraw、真实命令耗时，不能把执行时间计入 UI 预算。
- 相对门禁：对同场景 B/C，`C_p95 <= B_p95 + max(0.10*B_p95, 0.20ms)`（组件/adapter），PTY `+max(10%, 2ms)`；startup median `+max(10%, 5ms)` 且新增不超过 20ms（相对 B）；RSS median 新增 ≤2 MiB（相对 B），原有全套 UI 的预算另行保持。相对阈值与下表绝对阈值均满足。任何场景若 B 已违反绝对预算，不能直接宣称 C 达标；记录阻断，优化该路径或维持旧布局并注明历史债务。

| 指标 | 候选绝对目标（待实测） | 测试范围 |
|---|---:|---|
| 100 行首次渲染 P95 | ≤15ms | Bash/Read/Write/Diff，各工具完整适配+布局 |
| 同 key 热渲染 P95 | ≤2ms | 各工具，含双 slot gate |
| Resize 重排 P95 | ≤5ms | 100 行折叠，40/80/120/240 cols |
| 流式更新 P95 | ≤15ms | 100 行累计快照，Write/Bash |
| 新增启动 median | ≤20ms 相对 B | 独立进程，实际装载 |
| 新增空闲 RSS median | ≤2 MiB 相对 B | 同机同启动点 |
| 工具调用 normal 接管次数 | ≤1 | 每次调用（支持接管的路径为 1） |
| hidden call 内容高亮/布局次数 | 0 | 已接管的热 render，结果 preflight 单独计 |
| 新增 timer/轮询/执行进程/模型请求/token | 0 | 真实集成 + 静态依赖审查 |

压力场景：100/1,000/10,000 行、1 MiB 边界/超限、20,000 行边界、超长单行、ANSI 恶意序列、至少 1,000 次 partial（同时测 250/500/1,000 更新规模的累计 CPU，记录 bytes processed 和高亮调用次数）、1,000 历史工具卡片、50 次 resize/expand/theme 循环、10 次 session switch/reload。大 fixture 不套用 100 行绝对阈值，但必须满足相对门禁、bounded 工作/内存；无明显超线性回归（同固定输入上限和更新序列，对照 B/C 累计耗时与处理字节）。

内存：固定测试同一批历史数据，先热身再跑两个等长循环，测试进程可用 `--expose-gc` 在采样点 GC，生产不调用；记录 retained heap、RSS、每调用派生缓存计数/估算，报告 B/C 差值。1000 历史调用额外 retained heap ≤8 MiB 相对 B（候选目标）；重复 resize/expanded/session 循环新增 retained heap 不超过 2 MiB（两轮同一数据，GC 后），无随循环数单调无界增长。未达到则缩减保留缓存或退回旧 layout；不能以 GC 频率掩盖泄漏。整体旧 Plan 的全局预算仍适用，L0 记录实际可执行定义，不叠加每工具预算。

## 7. 配置、兼容性与发布范围

本次不引入复杂 preset 系统。沿用现有 `toolUi.enabled` 和 `tools.<name>.enabled`。在 pi-tool-ui 各工具配置新增可选 `layout: 'legacy' | 'omp'`，解析器显式允许；缺省 `legacy`，已有配置升级不改变布局，新安装仍默认关闭所有工具。用户在候选包通过对应门禁后显式选择 `omp`，不再设置一组相互矛盾的 showHeader、metadataPlacement、hideCall 开关。Bash 的无标题和底部状态是 omp layout 的固定规则；未来确有需求再扩展。pi-ui View 自身缺省也保持 legacy。

```json
{
  "toolUi": {
    "enabled": true,
    "tools": {
      "bash": { "enabled": true, "layout": "omp" },
      "read": { "enabled": true, "layout": "omp" },
      "write": { "enabled": true, "layout": "omp" },
      "edit": { "enabled": true, "layout": "omp" },
      "hashline": { "enabled": true, "layout": "omp" }
    }
  }
}
```

此示例只供所有对应门禁通过后的主动启用，不是自动修改生产配置的指令。现有 previewRows/previewLines/highlight/lineNumbers/showDuration/showCwd/ansi 等配置继续有效；`hideHashAnchors` 现有行为不得通过本次悄悄改变，若未生效则在兼容文档明确，后续另行实现可信协议。无效 layout 按既有严格解析器行为禁用该工具、给有限诊断；不改变其他配置的校验语义。配置启动/经验证的 reload 生效；首版不增加热切换命令。

每个工具独立标记 `full`（正常 final 与所有适用的 partial 均通过）、`final-only`（final 通过，适用 partial 保留 split）、`legacy`（normal final 未通过）。宿主没有 partial 时，call→final 可达到 `full`。媒体、未知结果的原生回退及 §2 已登记的 Pi 布局差异按各自条款验收。发布可包含已过门禁的 `full` 和 `final-only` 工具，并在示例及发行说明标明限制。五类工具均为 `full` 且满足 §13 时，才可声明本计划范围完整交付。

## 8. 详细实施任务与阶段门禁

任务执行规则：每任务先写会失败的回归测试（确实没有可构造失败的文档/取证任务除外），再实现最小改动，跑相关及完整测试，独立 Reviewer 审查后合并。每个 gate 记录实际命令、版本、证据文件、commit、Reviewer 结论。失败停止依赖路径，其他独立切片可继续。不接受只给设计说明或 synthetic fixture 代替真实宿主验证。

### L0 — 基线、静态证据和真实最小探针（唯一可无前置开始）

| ID | 实施动作 | 交付与通过标准 |
|---|---|---|
| L0-01 | 固定两个仓库及 Pi/OMP commit，读取已安装 package/lock/exports、实际 Node/Bun 和 Pi SDK；核对当前源码与 tarball | `docs/layout-compatibility.md` 版本表、源文件 SHA、差异；若版本不同以实装重审 F01–F17 |
| L0-02 | 对 1.1.1 复跑现有 test/typecheck/lint/build、真实产品 PTY、A/B、历史回放；保留旧结果截图 | baseline 单测不少于原报告 60 项（实际仓库测试数量变化须记录），原测试不可删除或降低断言；失败先修基线或记录已存在阻断 |
| L0-03 | 采集 A/B 性能基线，按 §6.5 固定 fixture 与脚本；采样 disabled/startup 及每个工具 | `docs/evidence/layout-baseline.json` + raw samples；能复跑并归因，未测不得填数值 |
| L0-04 | 用隔离 Pi 确定性 provider 创建最小 renderer，记录 callback 与 Component.render 顺序、每 slot width、lastComponent、state identity、flags、原生 updateArgs/updateResult 触发次数 | `docs/evidence/slot-probe.json`；真实 initial/argsComplete/executionStarted/partial/final/replay/resize 顺序与 §4 对账 |
| L0-05 | 验证方案 A 的零行、同轮同宽 preflight、布局复用和异常回退。覆盖 adapter/render throw、空行、媒体、width 变化和 Bash 原生计时生命周期 | PTY 无空窗、重复卡片或幽灵点击。按 §9.4 验证自定义路径无额外周期刷新。逐工具记录 A/B/C |
| L0-06 | 验证 default/self 的宽度、outputPad、背景、MouseRegion、展开和回放。用同一固定 shell 覆盖正常卡片与回退 | §5.2 等式与实机一致。逐工具记录外层背景、上下 padding、点击及媒体结果，按 §4.5 判定 shell |
| L0-07 | 验证 args/content/details 是否可原地变化，主题变化是否更换对象，宿主 invalidate 与 render 的关系 | 缓存失效规则和 theme key 证据；不能证明引用稳定则不用引用单独判等 |
| L0-08 | 采集实际工具数据：Bash success/error/empty/partial/压缩 final，Read 文本/图片/unknown block/Hashline/续读，Write args streaming/complete→无 result/final，Edit/Hashline single/multi/partial/error/no-op | 脱敏 fixtures + provenance（工具名/版本/调用顺序）；不读取真实用户文件作为公开 fixture |
| L0-09 | 核对 Approval Gate、Shell Compressor、Hashline 是否修改工具定义/结果；枚举生产扩展所有者、实际配置；确认安全回退 | OFF/ON 执行计数、原生结果/审批对照设计；不主动关闭生产 gate；冲突必须先解决 |
| L0-10 | 从 §1.1 固定本地 OMP commit 采集 Bash、Read、Write、Edit 及 Hashline 模式的终端参考 | `docs/evidence/layout-fixtures.md` 记录源码路径、正常/错误/窄宽/streaming 对照，覆盖 Bash 空输出、Read 请求范围、Write 调用与 final 标题、Edit/Hashline 多文件与纯操作 |

**G0-Base**：L0-01/02/03/09/10 证据齐全，原版本可回滚，构建脚本可复跑。**G0-Slot(tool,stage)**：L0-04/05/06/07/08 通过该工具的具体阶段；必须记录 A/B/C 结果，不要求所有工具一次通过。若只缺运行环境，标 `blocked`，允许并行开展不依赖该宿主行为的纯组件测试，不允许合并未验证的 slot 逻辑。独立 Reviewer 确认事实与可执行门禁。

### L1 — pi-ui 公共能力（先复用，后扩充）

| ID | 实施动作 | 测试/验收 |
|---|---|---|
| L1-01 | 记录 Panel/ToolCard/Views API/exports 快照；决定最少新增字段，保留 legacy 分支 | 新旧 typecheck、所有公共入口 import；旧 snapshot 不变 |
| L1-02 | 实现可选 frame label/header/footer，优先级和宽度预算；使用原有 ANSI 与 width | W=0/1/2/3/4/5/10/20/40/80/120/240、长路径、CJK、组合符、空标签、metadata 过长 |
| L1-03 | 实现 named section 分隔线、footer 底边嵌入、空 section 去除；保持旧 Panel children | 单分区/多分区/空输出、error、borderless、rounded/其他既有 border、padding 0/1/3、背景透明 |
| L1-04 | ToolCard 可选 header/footer 与 Panel 复用；共享 path label 函数（优先现有 middleTruncate） | 既有 ToolCard API 可用；不新增无消费者框架；header metadata 颜色不被错误 sanitize |
| L1-05 | 将 View 支持的 layout 参数以 additive 方式加入；保留 CodeFrame 和 diff exports | 所有旧消费者编译；旧 Edit/TODO/Approval/SegmentBar/Prompt 快照回归 |
| L1-06 | 建立轻量缓存测试 harness，使用计数 highlighter/child.render 测 hot render 和 resize | 相同 key 不再次计算；theme/expanded/content 正确失效；派生缓存上限可审计 |
| L1-07 | Gallery 增加纯本地 fixture：无标题、有底边、有分区、超窄与各种工具样式 | 无模型/执行/I/O 依赖；运行 `npm run gallery` 或当前实际脚本；记录截图/输出 |

**G1-Shared**：公共接口、width/ANSI、legacy API/snapshot、包产物构建、纯组件性能测试全部通过；独立 Reviewer 确认无重复基础框架、无破坏性 API。pi-ui 可独立发布（先 candidate tarball，尚未授权不得修改 latest dist-tag）。对端契约写入 pi-ui `docs/implementation-status.md` 并记录本 Plan 对应 SHA。

### L2 — Bash OMP 布局（优先产品切片）

| ID | 实施动作 | 测试/验收 |
|---|---|---|
| L2-01 | BashView 新 layout：header 隐藏、Command/Output 作为 sections、底部 status/duration、空输出紧凑 | snapshot、折叠/展开、长命令、cwd 标识、真实 error、未知 duration |
| L2-02 | 注入已有 Pi highlighter，使用实际 `command.highlight`，多行 command 正确换行、前缀不入源码 | highlight ON/OFF、失败纯文本、非 ASCII、shell 引号、多行；命令原文不变 |
| L2-03 | 实现 §4 PairPlan/CallGate/ResultGate；Bash resolver allowlist 增 renderCall；仅在 layout=omp 启用 | call→partial/final、无输出长静默、一次接管、原生 callback 回退；legacy resolver 行为完全不变 |
| L2-04 | 复用 BashView/Panel，移除重复组件/高亮；必要时采用 §6.3 bounded tail（先测再改） | 热渲染计数、large output、resize、ansi/reset/截断；final 覆盖 partial，不能恢复被压缩数据 |
| L2-05 | 修正 Bash cwd 可信度、真实非文本结果走原生；保留 Shell Compressor final、native truncation/fullOutputPath | 真实 A/B 输出、模型结果及执行计数完全等价；原生截断和 UI collapse 不混淆 |
| L2-06 | 真实 PTY 走 allow/deny/timeout/abort、partial/no output/final、history/reload | 审批门禁保持，command/Output 各出现一次（normal）；原生回退不丢数据 |

**G2-Bash**：G0-Slot(Bash,对应阶段)、G1-Shared、L2 全通过；性能相对门禁通过。若只支持 final-only，标注并通过 split partial 测试；失败回到 legacy，不影响原工具执行。

### L3 — Read/Write 标题及反馈修复

| ID | 实施动作 | 测试/验收 |
|---|---|---|
| L3-01 | ReadView title path/range，WriteView title path/lineCount；移除重复正文装饰；复用共享 frame | 普通/长路径、实际 range vs requested range、空文件/0 行、Hashline raw anchor、窄宽信息保留 |
| L3-02 | Read call 不再在未知结果前无条件隐藏；最终 image/mixed/unknown 均成对 native fallback | 图片扩展名与真实 block 不一致（含无后缀），showImages 开关、历史图像、路径存在且仅一次 native 语义，不复制媒体 |
| L3-03 | Write call 在 argsComplete 到 final 之间仍有输入反馈；按 §2.3 tail/head 规则 | args streaming→complete→execution→无结果→final，取消/拒绝/错误；不提前成功、不丢草稿/预览 |
| L3-04 | 保留 Read 原文，验证实际范围来源，记录 `hideHashAnchors` 支持范围 | 对照文件末尾的同形文字和 Pi 实际追加的续读提示，覆盖有/无结构化边界。边界不明时省略实际范围 |
| L3-05 | Read/Write 保留 View/Panel 或小型派生缓存；Write 超限尾部/高亮上下文按 §6.4 | 100/1000/10000 行、20k 边界、非追加修改、跨行语法、主题仅变非 text 色、resize/expanded |
| L3-06 | 复跑 1.1.1 的 Read/Write 产品 A/B、Hashline A/B、历史回放、真实生产配置的隔离 smoke | 旧 60 测试中的相关用例无退化；每工具独立通过 §9、§6.5 |

**G3-Read / G3-Write**：分别依赖 G0-Slot 与 G1-Shared，真实 normal/fallback/媒体（Read）及参数流（Write）通过。不能因另一个工具未通过而更改此工具的门禁。

### L4 — Edit / Hashline 单卡片去重（不重写 Diff）

| ID | 实施动作 | 测试/验收 |
|---|---|---|
| L4-01 | 在 EditView 新 layout 分单文件与多文件，移动单文件 fileStatusLine 的可信字段到 header；保留所有警告/操作/错误 | +/−、rename、create/delete、no-op、truncated、部分成功、未知统计、多文件 maxFiles 与 expanded |
| L4-02 | Diff factory 仅在可信 final model + 成对安全接管时隐藏 Call；resolver 增 renderCall allowlist（保留原 shell） | 成功/unknown patch/error/no-op、历史/resize、执行期间仍有 call，fallback 路径保留 |
| L4-03 | 缓存 key 复核 args/details/status/theme/expanded，不改变原有 adapter 解析算法 | 同 details 但 args/path 变化、主题切换、同调用缓存；原有 fixture 与输出统计等价 |
| L4-04 | Native Edit、Hashline 产品 A/B：同文件修改字节、同工具调用/result、同 Diff 统计；多文件部分失败不伪造成功 | 独立真实 PTY，Hashline 可选无安装环境与安装环境各验证；无重新读取磁盘用于 UI |

**G4-Edit / G4-Hashline**：原有 Diff 回归无失败，normal final 单卡片，fallback 与执行反馈保留，性能预算通过；不能因为 Hashline 不可用而阻断原生 Edit。多文件 fixture 若需要分文件显示则是一个外框内多分区，不要求所有路径进同一标题。

### L5 — 性能与生命周期收敛

| ID | 实施动作 | 验收 |
|---|---|---|
| L5-01 | 跑 §6.5 A/B/C 对照、定位热路径分配/重复计算 | raw samples、median/P95、判定表；所有启用工具相对与绝对门禁同时通过 |
| L5-02 | profile 高亮次数、bytes processed、layout/frame cache hit、双 slot preflight 成本 | hidden Call 热路径高亮/布局 0；result 不重复计算；无递归 invalidate |
| L5-03 | 压力测试 1k 历史卡片、1k partial、长输出、会话切换/reload、resize/expand/theme | bounded cache、retained heap/RSS 门禁；无错误残留/重复/数据泄漏 |
| L5-04 | 仅对实测热点做修复，保留行为测试；禁止扩大到全局框架 | 每项优化有前后证据；优化未达标关闭该 layout，不删安全检查 |
| L5-05 | 完整旧套件与新 fixture 回归，独立性能 Reviewer 复核原始数据和统计公式 | 不能只看平均值；记录机器、样本、阈值、是否存在历史债务 |

**G5-Perf**：每个声明支持的 layout 独立达标，合并启用集合亦达标；未通过的工具保留 legacy，候选包可发布已验收子集但不得宣称完整 OMP 对齐。

### L6 — 集成、发布、回滚

| ID | 实施动作 | 验收 |
|---|---|---|
| L6-01 | 实际 package tarball 安装：先 pi-ui candidate，再 tool-ui candidate，精确锁版本；检查 exports、types、require/import、peer omit | 无第二套 Pi runtime、无新参考项目依赖、lazy load 仍正常、旧消费者兼容 |
| L6-02 | 全工具联合测试：Approval Gate、Shell Compressor、Hashline、pi-prompt、TODO/Goal/Subagent（实装时） | OFF/ON 执行语义及 UI 共存；原有审批和输入焦点不变 |
| L6-03 | 设置隔离 Agent 目录验证 legacy/omp/disabled、未知工具、未安装 Hashline、旧 hashline-diff 冲突 | legacy 和禁用安全；同一个工具唯一 owner；不自动删除/卸载旧扩展 |
| L6-04 | 对当前用户配置的副本 smoke；验证 rollback：layout 改 legacy、禁用单工具、精确回退 tool-ui 1.1.1 + pi-ui 0.8.1 | 不修改生产 settings；恢复原生/旧版显示，配置兼容；回滚命令实际执行成功 |
| L6-05 | 记录两个 repo commit、发布候选版本、lock integrity、支持矩阵、差异与性能报告；独立规格/质量/安全 Reviewer | 无开放阻断/高风险缺陷；未验证项不得标 passed |
| L6-06 | 发布顺序：pi-ui candidate → tool-ui candidate → 隔离实际安装 → 用户批准后更新生产；版本占用/兼容再确认 | 实际 npm pack/install 与 dist-tag 证据；不把 candidate 标为 latest，除非用户授权且 gates 全通过 |

**G6-Release**：G5-Perf、每个被启用工具 gate、§9/§10 行为、包安装及回滚通过。发布声明以 §7 支持矩阵和 §13 为准，逐项记录 `final-only`、`legacy` 及已登记的 Pi 布局差异。生产部署仍需用户批准。

## 9. 测试矩阵与行为等价合同

### 9.1 自动化层次

| 层 | 目的 | 命令/证据 |
|---|---|---|
| pi-ui unit/snapshot | frame、width、sanitizer、旧 API、cache、preview | `npm run typecheck`、`npm test`、`npm run build`（以实际 package scripts 为准） |
| pi-tool-ui unit | resolver allowlist、config、adapters、slot plan、fallback | `npm run typecheck`、`npm run lint`、`npm test`、`npm run build` |
| integration | 真实 SDK callback、工具结果 fixture、审批/压缩 OFF/ON | 复用仓库现有 harness，不用 mock 替代真实 host；记录具体测试脚本路径 |
| PTY | 实际渲染/streaming/expand/replay/resize/媒体 | 复用仓库 `tests/pty` 的现有入口，L0 登记确切命令；本地确定性 provider |
| package smoke | pack、omit peer、lazy import、独立运行 | `npm pack --dry-run`、`npm pack`、隔离目录实际 install/launch；lockfile 完整性 |
| benchmark | CPU/latency/RSS/retained heap | pi-ui 已有 bench/heap/coldstart/stress scripts；tool-ui 新增最小 fixture runner（仅测试代码） |

命令未在本机执行的不能写成通过；不要在 CI 里默认联网请求模型。原有测试不能被删除、skip 或弱化以便通过；旧快照只有明确视觉改动的 omp layout 才允许更新，legacy 快照保持。

### 9.2 关键场景（每行均须记录实际断言）

| ID | 场景 | 必须满足 |
|---|---|---|
| T01 | 无 args、partial args、argsComplete、executionStarted 无 result | 至少工具名/输入反馈可见，无虚假成功 |
| T02 | 同轮首次 partial、final、无输出、错误、取消/拒绝 | call 与 result 不重复，normal 接管后仅一张卡片；unsupported 保留原生 |
| T03 | adapter throw、View 构造 throw、render throw、空 result rows | 不隐藏唯一输入/诊断；同帧安全 fallback；不重新执行工具 |
| T04 | call/result render 顺序、width 不一致、重复 render、resize、宿主 invalidate | 成对正确、无递归请求；不能证明同帧则按 B/C |
| T05 | 展开/折叠、鼠标点击各 slot、零行区域 | 原生 expanded 正确，零行无幽灵区域；无新增快捷键 |
| T06 | Bash 静默运行、partial output、final Shell Compressor | 运行反馈连续，final 是宿主权威，不拼接旧 partial；执行一次 |
| T07 | Bash ANSI/CR/tab、超长命令/输出、无 stdout、stderr/error | 无终端控制副作用；诊断保留；无伪造 exit code |
| T08 | Bash truncation by lines/bytes、fullOutputPath | UI collapse/native truncation/cap 区别，路径只展示不读取 |
| T09 | Read offset/limit、无范围、空文件、首行超限、续读提示 | 核对可信正文边界与实际范围。边界不明时保留原文并省略实际范围。已知诊断不编号 |
| T10 | 普通内容恰好像 Hashline anchor/续读提示 | 保留原文；来源不足不伪造协议，不错误隐藏路径 |
| T11 | Hashline Read 真协议、图片/混合/无扩展名 image、showImages | 正常文本不重复装饰路径，媒体原生生命周期，原生 payload 不改变 |
| T12 | Write 参数 1k 次追加/替换/缩短、空内容、CRLF/末尾 LF | 正确 tail/head、真实行数、待执行反馈、错误诊断；无再次写入/读取 |
| T13 | Write 跨行注释/字符串/HTML、超限 tail | 高亮与可信上下文一致或纯文本；不谎称完整末尾 |
| T14 | Edit single/rename/create/delete/no-op、未知 patch/error | Diff 统计和操作不变，正常单卡片；其他保留原生 |
| T15 | Hashline 多文件、部分成功、not_written、warnings | 每文件状态独立，不隐瞒诊断，不聚合不可信统计 |
| T16 | 历史 replay、同 toolCallId 不同 Session、reload | 无跨会话缓存污染、旧组件无资源泄漏 |
| T17 | theme 原地变化（非 text 颜色）、pad/width/expanded | 真实失效，无双重 pad；每行 cell width 合规 |
| T18 | 1k historical cards、1k partial、缓存/GC 压力 | §6.5 阈值；无无界缓存、隐藏 Call 无高亮 |
| T19 | 未知工具、disabled、legacy、resolver 冲突 | next 一次，不接管未知工具；原有 resolver 与默认开关不变 |
| T20 | 原生 Approval allow/deny/timeout/abort、后续 hook/commandPrefix/spawnHook | gate 保持唯一权限责任。审批挂起且执行计数为 0 时显示处理中。OFF/ON 最终执行次数及授权结果等价 |
| T21 | headless/RPC/print、没有 Hashline/OMP/Powerline | 原生功能独立运行；不新增模型/token/命令 |
| T22 | package tarball、peer omit、旧 consumers、rollback | 实际安装成功、single Pi runtime、旧版本/原生恢复 |

### 9.3 安全及 A/B 测试具体口径

使用相同确定性 provider、相同输入、同样配置和临时工作区；A 原生、B 1.1.1、C 新版。所有执行使用无害本地命令、临时文件和可观测执行计数。对 Shell Compressor 必须用同样压缩开关/阈值；记录 partial/final 是否不同。仅对 UI 层改动，比较工具 Schema、模型请求 payload、工具调用参数、实际执行命令/cwd、文件写入字节、工具结果 content/details、Session entries、审批决策/执行次数、模型请求次数及 token。可在测试中排除事先声明的非语义动态字段（时间戳、随机临时目录、运行耗时、随机 ID），不得排除输出正文、错误、权限结果、路径语义、压缩内容；记录原始和归一化两份证据。严禁将“模型没有付费”当作请求数为零；要统计 renderer 相对 baseline 新增请求数为零。

Approval Gate 的原有边界不由 Renderer 重新证明；仅验证新 Renderer 不改变已支持安全路径。审批拒绝/超时/审批期间取消执行计数必须为 0；允许时为 1（测试单次命令）；已有 Gate 无法证明最终授权绑定的路径仍由 Gate 阻止，不因 UI 增加新授权入口。渲染的命令只是可见 tool args，不是安全审批依据；不能从视觉卡片反向决定批准。

### 9.4 Slot fallback 的精确验收补充

Call 仍可见时，ResultGate 只展示原生 result 或安全 output-only 诊断。Call 已隐藏且无法同帧恢复时，使用含必要输入和真实诊断的 combined fallback。每帧只选一条回退路径，并标识实际触发的安全上限。对必须成对原生回退的媒体或未知结果，在 callback 阶段选定原生路径，并按 §4.5 验证固定 shell 行为。

Pi 1.6.0 的 Bash 原生 call 会记录起始时间，原生 partial result 可启动定期 invalidate 的 interval，原生 final 会清理。正常自定义路径禁止预调此类有副作用的原生 callback，Bash render-time 失败使用安全文本回退。实际进入会启动原生 timer 的路径时，同一调用维持该原生生命周期直至清理。G0 须验证正常接管无额外 interval 或周期刷新，并验证原生路径的 final、取消与 reload 清理。把回退准备成本计入基准，无法满足时按 §4.4 降级。

## 10. 安装、发布与回滚操作

### 10.1 安装与候选包

1. 在两仓库独立分支/worktree 固定基线。先完成 G0，再发布候选 pi-ui tarball；tool-ui 依赖精确候选版本，实际 `npm pack` 后在隔离目录安装，检查 dependency tree 和 lockfile。不得依赖开发者本地链接才可运行。
2. pi-ui 当前 exports 为 `.`、`./diff`、`./views/{edit,todo,approval,bash,write,read}`、`./core/theme`；全部保留，禁止迫使消费者改 import。保留 optional peer 策略及 Pi 1.6.0 实际支持范围；未验证新 Pi 不扩大声称兼容范围。tool-ui 现有 lazy loading `createRequire` 的实际 Node/Bun 兼容性继续真实测试，不能仅 TypeScript 编译。
3. 检查生产安装路径及 settings 的加载来源，测试仅使用隔离 `PI_CODING_AGENT_DIR`，按实际 Pi CLI/配置能力安装；记录真实命令到 evidence。包版本占用/发布权限在 L6 确认，版本冲突时更新候选版本与依赖/lock/文档，不强制覆盖已发布版本。
4. 通过独立 Reviewer 和全部适用门禁后生成 candidate 交付，不自动发布/推送/升级用户环境；用户授权后再执行对应发布与生产切换。不要在未通过门禁时将 latest/next 标签提升为稳定版本。

### 10.2 回滚优先级

- R0：将受影响工具 `layout` 改为 `legacy`，重启或已验证的 reload；不影响其他工具，也不卸载任何包。
- R1：将对应 `toolUi.tools.<name>.enabled=false`，恢复下游/原生 renderer；必要时 `toolUi.enabled=false` 全部回退。
- R2：恢复备份 settings（含旧 layout 字段处理，1.1.1 strict parser 不认识 layout；回退版本前必须移除新增字段或恢复原配置）；精确安装原 tool-ui 1.1.1 及其锁定 pi-ui 0.8.1，核对实际依赖，不直接升级/降级其他 pi-ui 消费者。
- R3：如果原工具与旧扩展冲突，停止加载新 renderer 并重启，确保只保留一个 owner；默认回退原生 Pi，不要求安装 hashline-diff、OMP 或 Powerline。

每个回滚路径在 L6 隔离环境实际执行。备份由用户批准的部署动作生成，不在 render/session event 中自行写生产配置。若运行中发生高风险故障，立即停止新 layout 并按 R0/R1 重启，不尝试修补宿主内部状态。

## 11. 代码质量、独立审查与实施组织

- 使用现有 TypeScript strict/typecheck/lint；新增代码使用公开 SDK 类型（本计划示意类型不是 SDK 声明）；不增加泛型/类型断言绕过边界。既有 `as never`/宽泛 RendererLike 只有触达改动路径时才最小收敛，禁止全仓类型重构。
- 每个模块单一职责；共享的 slot helper 不依赖具体工具；配置纯解析、适配器纯归一化、View 纯渲染；公共库不读取 Pi Session/磁盘、不启动执行器。使用现有 imports 和工具链，无新增依赖除非独立 ADR 证明必要并获批准。
- 控制流简单可审计；所有外部数据验证类型、数量范围和空值；异常捕获必须有安全回退，诊断限量且不包含敏感 stdout/命令；不得静默吞掉原生失败。避免重复字符串、宽度计算、高亮、cache 层；不以 LOC 数量代替质量。
- 每个 Coding 任务 TDD + 独立 Reviewer Subagent，至少覆盖规格一致性和代码质量；权限相关路径额外安全 Reviewer，性能相关路径附原始 benchmark。Reviewer 不得是实现者同一角色的自评；不可用/失败标 blocked，不伪造通过。
- 并行策略：L0 证据可按工具分工；L1 公共接口冻结前不并行改共享 Panel/ToolCard；L2/L3/L4 在 G1 通过后可按文件独立 worktree 并行，但 resolver/config/index 公共文件由一个 owner 串行合并；L5/L6 在合并候选 commit 上重跑。不得多个 subagent 共同修改同一文件造成覆盖。
- 不要求每个任务创建新框架；所有新抽象必须至少一个实际消费者，跨工具抽取要有真实第二消费者；首版优先简单同步纯函数。已有稳定功能不在此次范围内时保持不动。

### 11.1 阶段依赖图

```text
L0 → G0-Base ───────→ L1 → G1-Shared
 ├─ G0-Slot(Bash) ───────────┬→ L2 → G2-Bash ─────────┐
 ├─ G0-Slot(Read/Write) ─────┼→ L3 → G3-Read/Write ──┤
 └─ G0-Slot(Edit/Hashline) ──┴→ L4 → G4-Edit/Hashline ┤
                      (all also require G1-Shared)   │
                                                     ▼
                           L5 (accepted set) → G5-Perf → L6 → G6-Release
```

一个工具的 G0/G2–G4 失败，只阻断该工具的新布局和完整对齐发布声明；其他已通过切片可以继续。G0-Base 若阻断（如包不可复现、现有安全回归），不得进入产品候选发布。共享 API 变更若造成现有消费者不兼容，整个共享包发布阻断，先修复。

## 12. 风险登记与止损

| 风险 | 严重性 | 检测 | 处理 |
|---|---|---|---|
| callback order/width 不满足配对 | 高 | G0-Slot | final-only 或 legacy，禁止私有 workaround |
| 隐藏 call 后 result 渲染异常 | 高 | T03/T04 | 同帧 preflight、成对回退；无法证明即禁用接管 |
| 图片识别靠扩展名导致路径丢失 | 高 | T11 | 最终媒体 block 权威，paired native |
| Write argsComplete 无结果期间空窗 | 高 | T01/T12 | 持续可见 call，不猜测 final |
| 审批或 Shell Compressor 被影响 | 高 | T06/T20 | 执行等价不通过即停止发布 |
| 误标 exit/cwd/status 或丢失真实诊断 | 高 | T02/T07 | 公开可信字段、原始诊断，未知省略 |
| Hashline/续读正则误识别 | 高 | T09/T10/T11 | 原文保留，缺证据不隐藏内容/不声明范围 |
| Theme/cache identity 错误 | 中高 | T17 | callback 边界有效 revision，正确失效 |
| 重复高亮/全量 wrap 导致卡顿 | 高 | G5-Perf | 复用/有界优化，必要时保持旧布局 |
| 历史缓存累积 | 高 | T18 | 单项有界缓存、放弃大 expanded 保留 |
| width/ANSI/控制字符异常 | 高 | T07/T17 | 现有 sanitizer + cell width，安全回退 |
| 公共 API 破坏旧消费者 | 高 | G1-Shared/T22 | additive 字段、legacy 默认、版本对账 |
| resolver 所有权竞争 | 高 | T19 | 互斥配置、停止加载冲突扩展；不依赖 load order |
| 版本/发布漂移 | 中高 | L0/L6 | 固定 SHA/tarball/lock，候选版本重检 |
| 测量噪声造成错误结论 | 中 | §6.5 | 交替多轮、原始数据、绝对容差与独立 review |

风险表不代表缺陷已发生或已修复；每项只可通过实际证据关闭。

## 13. 最终 Definition of Done（DoD）

| ID | 验收条件 | 证据/门禁 |
|---|---|---|
| A01 | 原生工具执行/Schema/结果/Session/审批等价，新增模型请求/token/执行为 0 | §9.3、G6 |
| A02 | OMP normal Bash 无标题、命令在框内、Output 分隔、底部真实状态/耗时 | G2、fixture、PTY |
| A03 | Read 路径进入标题，证据充分时显示实际范围。路径装饰一次，媒体走原生 | G3-Read |
| A04 | Write 路径与成功 final 的可信行数进入标题，tail/head 反馈及无结果期可见 | G3-Write |
| A05 | Edit/Hashline final 去重，单/多文件操作与诊断不退化 | G4 |
| A06 | 每个支持的 normal final 只一张卡片，命令/路径/正文各一次；原始内容中的相同文字不算 UI 重复 | G0-Slot、T02 |
| A07 | 支持的 partial 接管正确；final-only 差异显式登记，不冒称 full | G2、支持矩阵 |
| A08 | call/result 未合并 Component；同轮安全决策、render-time exception 回退，零行无幽灵点击 | T03–T05 |
| A09 | 所有终端宽度/ANSI/主题/pad 安全，legacy 外观及公共 API 保持 | G1、T07/T17 |
| A10 | UI collapse/native truncation/safety cap 区别清楚，真实输出/诊断保留 | T08–T15 |
| A11 | 缓存有界、隐藏 call 不高亮/布局、相同 key 不重复 result 计算 | G5 |
| A12 | 相对 1.1.1 与绝对性能/RSS/heap 门禁通过（被启用工具及合集） | G5 raw samples |
| A13 | 无新增 timer/轮询/进程、无全局 ToolCall Map、无私有字段或 monkey patch。Bash 自定义路径无额外周期刷新，原生回退验证清理 | §9.4、G0、G5 |
| A14 | 原有单测、产品 A/B、历史回放、Hashline A/B、流式预览及生态 smoke 无退化 | G3–G6 |
| A15 | 原生 expanded、鼠标、图片、审批焦点及 pi-prompt 输入行为不变 | T05/T11/T20、G6 |
| A16 | Hashline 可选，未安装 OMP/Powerline/hashline-diff 的环境正常构建与运行 | T21/T22 |
| A17 | 包 exports/peer/lazy import/实际 tarball 安装、版本及 lock 可复现 | L6-01 |
| A18 | 工具级 legacy/disabled 和 1.1.1 回滚实测通过，旧配置兼容 | L6-04 |
| A19 | 两仓库文档、版本、commit、支持矩阵与发布说明一致 | L6-05 |
| A20 | 独立规格、代码质量、安全、性能 Reviewer 通过；无开放阻断/高风险问题 | 每 gate 及 G6 |

A01–A20 全部满足且五类工具均为 `full` 时，可声明本计划范围完整交付，并列出 §2 已登记的 Pi 布局差异。存在 `final-only` 或 `legacy` 时，只发布已验收的能力范围，发行说明列出差异。未通过的布局保持 `legacy`。所有发布范围均须通过适用的行为、回退和性能门禁。

## 14. 证据与交付清单

建议 pi-tool-ui 仓库新增/更新：

```text
docs/omp-layout-alignment-plan.md             # 本文
 docs/layout-compatibility.md                 # G0 源码/运行契约与支持矩阵
 docs/implementation-status.md               # 实际任务/gate 状态
 docs/evidence/layout-fixtures.md             # 视觉 fixture 与 OMP 固定参考
 docs/evidence/layout-baseline.json           # A/B 基线与环境
 docs/evidence/slot-probe.json                # host 实测顺序/width/flags
 docs/evidence/layout-regression.json         # PTY/行为等价矩阵
 docs/evidence/layout-performance.json        # A/B/C 原始样本索引与判定
 docs/evidence/layout-release.md              # 包、版本、SHA、安装、回滚、review
```

pi-ui 更新已有 `docs/implementation-status.md`、README/CHANGELOG、组件 API 测试及 gallery，记录对端本 Plan commit；不额外复制整份旧计划。若目录已有等价文件，以已有文件为准，证据索引必须可追踪。本文提供下载文件，不代表两个仓库已经写入或提交。每项 evidence 使用如下字段（JSON/YAML/Markdown 均可，字段齐全）：

```yaml
id: G0-Slot/bash/partial
status: pending  # pending | blocked | passed | not-applicable（需理由）
baseline_commits: []
candidate_commits: []
versions: {}
commands: []
fixtures: []
observations: []
assertions: []
artifacts: []
reviewer: null
remaining_risks: []
```

`not-applicable` 只允许用于明确非目标或不存在的宿主阶段（例如原生 Read 没有 partial）；不能用于审批、原生回退或性能等硬门禁。失败记录不能被成功记录覆盖，应保留重试前后的证据。默认所有运行门禁为 pending；静态 F01–F17 是本次远端核对证据，尚待本机版本对账。

## 15. 首个实施指令（可直接交给 Coding Agent）

从 L0-01 开始；在任何实现前锁定两个 repo 和实际 Pi 版本，确认生产已安装 1.1.1 + 0.8.1 的报告与本机一致，复跑旧测试和性能基线。使用隔离 Agent 目录、本地确定性 provider，先完成最小双 slot 同帧探针，尤其验证 `renderCall` 先于 `renderResult`、result preflight 与同宽度复用、图片 native 回退和异常可见性。若 A 失败，按 B/C 收敛并记录，不改变宿主。

L1 只补现有 Panel/ToolCard 的公共不足，保留 legacy 接口及所有已发布 exports。随后按 Bash → Read/Write → Edit/Hashline 的独立切片实施，优先把已有的重建/重复排版热点通过简单缓存消除；不预建复杂 runtime。任何性能优化都需真实 A/B 证据。每项 coding 必须独立 Reviewer，所有发布门禁通过后再请求用户批准生产升级。

**完成标准：OMP 风格布局、低额外开销、公共组件复用、原生 Pi 行为完全保持，且每一项均可通过测试和回滚证据验证。** 无法通过公开 SDK 实现的细节明确保留旧布局，而不是强行修改 Pi 核心。
