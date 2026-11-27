# OMP 布局对齐 — 兼容性与基线（L0）

- 日期：2026-11-27
- 对应计划：`docs/omp-layout-alignment-plan.md`（同步自 dotfiles `docs/pi-ui/pi-tool-ui-omp-layout-alignment-plan-v1.0.md`）
- 状态：L0-Base 静态与本地构建证据已记录；G0-Slot 与真实 PTY 证据待补，未通过任何产品门禁。

## 1. 版本锁定

| 项目 | 实测值 | 证据 |
|---|---|---|
| pi-tool-ui commit | `da75b0142cde70ceb2a7b46dbdbf1c3a93f833cc`（main，1.1.1） | `git rev-parse HEAD` |
| pi-ui commit | `b8e97e5328fb3f0a1adb9bfb0e4f5da40dda6168`（develop，0.8.1） | `git -C ../pi-ui rev-parse HEAD` |
| pi-tool-ui 依赖 pi-ui | `0.8.1`，registry tarball | `package-lock.json`：`sha512-8HTFFj1zP3c/xohH6RuWVyFD1QzOIdkq+TVFG1UoUq7I1qpgn9CsAXA394LsdrSF3mCA44Pqjj2lfQTD5P6aAQ==` |
| Pi CLI | `1.6.0` | `pi --version` |
| pi-coding-agent peer | `1.6.0` | `package.json` |
| pi-tui peer | `^1.6.0`，实装 `1.6.0` | `node_modules/@earendil-works/pi-tui/package.json` |
| Node | `v25.9.0` | `node --version` |
| pnpm | `11.17.0` | `pnpm --version` |
| Bun | `1.3.14` | `bun --version` |
| OS / 架构 | Darwin `26.7.3` / `arm64` | `sw_vers`、`uname -m` |
| OMP 参考 | 本地 `oh-my-pi`，固定 commit `1263bcd83293946b445e0561fc49a464366f0ead` | 计划 §1.1 |

## 2. 基线文件 SHA-256

### pi-ui（0.8.1）

| 文件 | SHA-256 |
|---|---|
| `src/components/panel.ts` | `ff541038927fe20214c682ec5c4ddc27250a2897cc1ab8d34e89eae20d6317a6` |
| `src/components/tool-card.ts` | `94d15354dcf912d39d1f609e454532ca6978d9e6c06f3aa7a762450238df14ed` |
| `src/views/bash.ts` | `f8cee6e0bc0c1f2d972f134fe3b2b8270c0ec6782b5a0c5cba79aa7a37c2da88` |
| `src/views/read.ts` | `0093bb928b469382dd386c437b4ba396e71103130c9f3749be93d1e38e701636` |
| `src/views/write.ts` | `7c698ef037378161ffd74a061657c434dae3359b5540249583f8be4a672ae5c9` |
| `src/views/edit.ts` | `20a01f19d5bfc255beb2097ed4e069739af90bfb03159042f08e30f1b14543bb` |
| `src/core/layout.ts` | `327903f5cc9ac4ecc91bc50c9a5618e114aead06d239b1817aa5e3ce3de3f408` |
| `src/core/ansi.ts` | `ecc6be970725c64236efebdd2354b59ec09131b1c58881bd625c33d0aa59ba53` |

### pi-tool-ui（1.1.1）

| 文件 | SHA-256 |
|---|---|
| `src/index.ts` | `0e12f018fe5d5b0c9d11e5c87f0a55beceff56b8e0f62b88603a269459cc303a` |
| `src/config.ts` | `77be7fb16b13eb94bc9a1fbe52139e5c90cc41b0f567b73cb74f100d3324bbad` |
| `src/integration/resolver.ts` | `b04751d38d3a3d2b888779d38ea119c8a0130b4f3275acf8104226ab3e2185ed` |
| `src/renderers/bash.ts` | `0ed4e8a670a3659ccc4c01e55aba97ca782cc3b81c37a62bd1c8c36394e48394` |
| `src/renderers/read.ts` | `35b95a9b015aef31612a35a2a6e503be85eaed558e5b5dc96978b4898b1716bd` |
| `src/renderers/write.ts` | `1b0ee82c9c88f1839247dfbffa85acc87dac08a98a1f58b0ec9d70a6992e3f7a` |
| `src/renderers/diff.ts` | `4f0b0c649e11acfedc55f401bde602d5a6a730c1ed783246aa4bded559ed961b` |
| `src/adapters/bash.ts` | `b3184c80dde876718449a1754e106974c6ba12182d7be3a61f08fd8c14290373` |

## 3. L0-02 基线复跑（2026-11-27）

| 仓库 | 命令 | 结果 |
|---|---|---|
| pi-tool-ui | `npm run typecheck` | 通过 |
| pi-tool-ui | `npm run lint` | 通过 |
| pi-tool-ui | `npm test` | 11 文件 / 60 用例通过 |
| pi-tool-ui | `npm run build` | 通过（提交前复跑） |
| pi-ui | `pnpm test` | 24 文件 / 171 用例通过 |
| pi-ui | `pnpm build` | 通过 |
| pi-ui | `pnpm typecheck` | 基线时失败于 `tests/unit/read-view.test.ts:76` 的 `exactOptionalPropertyTypes`；已按不降低断言的方式修复（移除显式 `undefined` 属性） |

结论：旧测试数量满足计划下限（pi-tool-ui 60 项），无删除或 skip；基线可复跑。

## 4. 静态审计对账（F01–F17）

计划 §1.2 的源码事实与本地 1.1.1 / 0.8.1 一致，未发现版本差异需要重审。逐项处理状态：

| ID | 状态 | 说明 |
|---|---|---|
| F01 | 已核对 | 依赖与 peer 见 §1 |
| F02 | 已核对 | `Panel`、`ToolCard`、四个 View 均存在 |
| F03 | 已实现（组件层） | L1 frame 能力；Reviewer 发现的顶边越界已修复 |
| F04 | 待实现 | L2 接通 Bash 命令/高亮/缓存 |
| F05 | 待实现 | L3 标题与缓存 |
| F06/F07 | 待实现 | L3 call 可见性 |
| F08/F09 | 待实现 | L4 resolver allowlist 与 final 去重 |
| F10 | 待探针 | G0-Slot |
| F11/F12 | 待探针 | L0-06/L0-07 |
| F13/F14/F15/F16 | 已知 | 在对应任务中按计划约束处理 |
| F17 | 待采集 | L0-10 OMP 参考 |

## 5. 门禁状态

| Gate | 状态 | 阻塞/依据 |
|---|---|---|
| G0-Base | 部分（本地构建/静态） | L0-03/09/10 证据待补 |
| G0-Slot(Bash) | pending | `docs/evidence/slot-probe*.json`：call 先于 result、同帧同宽、preflight 失败保留可见 call；缺 resize/媒体/replay/Width-pad 矩阵、框架 update 标识，未过门禁 |
| G0-Slot(Read/Write/Edit) | pending | `slot-probe-{read,write,edit}.json`：单一 final 回调下 call 先于 result、同帧同宽、隐藏 call 正常；流式/错误/媒体/回退/宽度矩阵仍待补 |
| G1-Shared | pending | L1 组件完成；候选 tarball 已在隔离目录导入验证，缺纯组件性能基线与独立复审 |
| G2–G6 | pending | 依赖前置门禁 |

未测项一律保持 pending，不以静态推断代替真实宿主验证。

## 6. L0-04/05/06 双 slot 探针（Bash，2026-11-27）

命令：

```bash
cd pi-tool-ui
uv run tests/pty/layout-slot.py
PI_SLOT_FAIL=1 uv run tests/pty/layout-slot.py
PI_SLOT_SHELL=default uv run tests/pty/layout-slot.py
```

证据：`docs/evidence/slot-probe.json`、`slot-probe-fail.json`、`slot-probe-default-shell.json`。使用 Pi 1.6.0 + faux provider，真实 bash 执行 `printf first; sleep 0.5; printf second`，renderer 只做日志与最小组件。

| 观测 | 结果 |
|---|---|
| 同一探针 epoch/生命周期内 `renderCall` 先于 `renderResult` | 是；5 组 partial/final 全部先 call 后 result。未记录宿主 updateDisplay id，不能证明同一 updateDisplay |
| 每帧 call/result 宽度一致 | 是；self shell 40/80/100，default shell 38/78/98 |
| 初始 args 流 / executionStarted 无 result | 多次 call callback，未提前渲染 result；无虚假成功 |
| result 提交后 call 隐藏 | 是；call 仍被宿主 render，但返回零行，内容准备发生在 result preflight |
| preflight 失败 | call 保持可见，result gate 输出安全回退，屏幕同时含 `OMPSLOT_CALL` 与 `OMPSLOT_FALLBACK` |
| final 后可见 call | 无（正常路径） |
| default shell 宽度 | 终端 40/80/100 → 子组件 38/78/98，`outputPad=1`；`W_eff=W` 已由 Box 扣减 |
| 新增 timer/轮询 | 未观测到自定义 timer；原生 partial 生命周期仍由宿主管理 |

### Read/Write/Edit 最小探针

命令：

```bash
PI_SLOT_TOOL=read  uv run tests/pty/layout-slot-tools.py
PI_SLOT_TOOL=write uv run tests/pty/layout-slot-tools.py
PI_SLOT_TOOL=edit  uv run tests/pty/layout-slot-tools.py
```

证据：`docs/evidence/slot-probe-read.json`、`slot-probe-write.json`、`slot-probe-edit.json`。

| 工具 | call callback | result callback | 配对 | 宽度 | 结论 |
|---|---:|---:|---:|---:|---|
| read | 6 | 1（final） | 1 | 100 | call 先于 result；result 后 call 隐藏 |
| write | 6 | 1（final） | 1 | 100 | 同上；参数流阶段无结果渲染 |
| edit | 6 | 1（final） | 1 | 100 | 同上；原生 edit 结果由宿主返回，未单独统计执行次数 |

未覆盖并保持 pending：resize 中途重排、媒体/未知结果、Read 图片/无 result 空窗、Write 参数流结束到 final 的可见性、Edit 失败/未知 patch 回退、历史 replay、审批等待期间的同帧表现。Read/Write/Edit 的 raw PTY 输出包含 `TOOLSLOT_CALL`，因此不能用屏幕文本证明 call 最终隐藏，只能由 render 事件证明。上述结果只解除“同帧同宽 preflight 可行性”，不等于 G2/G3/G4 通过。

## 7. 配置 `layout`（L7 预置）

`tools.{bash,read,write,edit,hashline}.layout` 已加入严格解析器：仅接受 `legacy`（缺省）与 `omp`；无效值关闭对应工具并给出一条诊断，不影响其他工具。renderer 已透传 `layout`，依赖 pi-ui 0.9.0。测试：`tests/unit/config.test.ts` 13 用例。

## 8. L6-01 候选包预检（未发布）

- `pnpm pack` 生成 `/tmp/pi-ui-pack/jackice-pi-ui-0.8.1.tgz`，SHA-256 `39ef427875cab914905f3b0c3f33561da766f554e818af4af1d1303996688984`。
- 隔离目录 `pnpm add --offline` 安装该 tarball，`get-east-asian-width` 单运行时依赖；9 个 exports 全部可导入（安装 pi-tui peer 后）。
- 实测 Bash/Read/Write/Edit omp 与 Panel frame 渲染通过。
- peer 省略时 `./views/approval` 因导入 pi-tui 失败，属既有可选 peer 行为；Pi 运行时提供。
- **renderer 接线**：`src/index.ts`、`renderers/{bash,read,write,diff}.ts` 已传递 `layout`，Bash 在 omp 下启用命令显示与注入高亮。该改动在 0.8.1 上类型检查与 62 个旧测试通过（额外字段被忽略，无行为变化）；在候选 tarball 上额外验证 Bash/Read/Write omp 渲染（`l6-wiring.test.ts`）。
- **阻断**：发布前需用户授权 bump 版本（候选 0.9.0）并发布；在此之前 `layout: "omp"` 对生产无效。

## 9. G5 性能预检（partial）

`uv run --with pyte python tests/pty/layout-perf.py` 采集 A/B/C 启动与空闲 RSS（20 次交替，B 修正为真正启用 UI）：C legacy `-1.67ms`、`-0.23MiB`；C omp `+1.10ms`、`-0.20MiB`，满足门禁。OMP 100 行组件首渲染/热渲染/resize 绝对门禁通过。

PTY 热路径（单进程 warmup 10 + 100 次）：B p95 `18.60ms`，C legacy `18.75ms`，C omp `18.19ms`，均通过相对门禁（允许 `20.60ms`）。冷启动逐进程数据受 16ms 帧相位影响，不作为门禁。1000 历史视图 retained heap：C omp `-0.71MiB`、legacy `+0.03MiB` vs B，均低于 8MiB。证据：`docs/evidence/layout-hot-latency.json`、`layout-history-heap.json`。
