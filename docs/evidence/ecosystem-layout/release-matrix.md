# Unified layout release matrix（候选，未发布）

状态：**BLOCKED**。证据已全量重绑 `@jackice/pi-tool-ui@1.2.8`（tarball `50ba374c…`，entry `8ddd6361…`）与 `@jackice/pi-ui@0.10.2`（`7670bf73…`）。第七轮已重跑 A05/A06/A07/joint/parallel/package-smoke/heap，并在对应 JSON 内写入 `tarballSha256`/`entrySha256`/`piUiSha256`；spec/code reviewer 签署 PENDING，registry 未发布。

| 门禁 | 状态 | 证据 |
|---|---|---|
| A-H0 宿主合同 | PASS | `card-layout/{baseline.json,host-contract.md,runs/}` |
| A-H1 pi-ui API | PASS | `pi-ui/docs/evidence/h1-geometry.json`，候选 `7670bf73…` |
| A-H2 | PASS | 第四轮 reviewer 签署；Write 终态 fallback/缓存/双扣 F/invalidate 均闭合 |
| A-H3 | PASS | `card-layout/geometry.json`；双宿主严格矩阵 40 例 |
| A-H3E 生态 | PASS | 7 仓库已用最终 pi-ui `7670bf73…` 重跑；`candidate-0.10.2.json` 全部更新 |
| A-H4 完整矩阵 | PASS | 1.2.8 tarball `50ba374c…`、entry `8ddd6361…`；双宿主 5 宽度 × P0/P1 × real/flip，40 runs/200 例；`joint` 90 例/宿主 PASS |
| A-H5 性能 | PASS | A0=`1.2.6+0.10.1`，A1=`1.2.8+0.10.2`，runs=30 交错；热 P95 1.7 -0.42%、1.8 +0.52%；启动 RSS 1.7 +1.95 MiB、1.8 +0.05 MiB；`consumer-performance-*` A1 候选仍为 `7670bf73…` |
| A-H5 heap（A0/A1） | PASS | 同一 `layout-history-heap.mjs`，3 次取中位数；A0(pi-ui 0.10.1) omp 2.6562 / legacy 3.4004 MiB，A1(0.10.2) omp 2.6597 / legacy 3.4037 MiB；delta omp +0.0035、legacy +0.0033 MiB；`layout-history-heap-final.json` |
| A-H5 打包/回滚 | PASS | 1.2.8 tarball 双宿主安装+回滚；`viewport-package-smoke-1.7.0.json`、`viewport-package-smoke-1.8.0.json`（各含 `50ba…`/`8ddd…`/`7670…`；候选安装 + 1.2.5/0.9.2 production 回滚）、`rollback-drill.py` |
| H5E | PASS | Ask/Task 启动 RSS/耗时/CPU/render 次数双宿主；Ask result=1，Task call=1/result=1 |
| A05 | PASS | `fault-*`（missing/throw/empty，双宿主）、`group-fallback` 双宿主 `callRows=[14]`、`resultRows=[0]`；`owned-fault-*-p{0,1}` resultRows 全 0；JSON 均含 `50ba…`/`8ddd…` |
| A06 | PASS | `mouse-*` 双宿主 padding 点击页面不变；`click-compare` 双宿主 native/group 均展开；单测 `fallback-group` 断言 padding click 不切换 expanded（`a06-mouse-upstream.md`）；JSON 含候选双 hash |
| A07 | PASS | 用 `/tmp/pi-h4-128` 安装的 1.2.8 重跑直连 Ghostty：magenta 1,032,240 px，PASS；tmux 图片 KNOWN-UPSTREAM，owner 已接受豁免（`ghostty/report.json` 含 `50ba…`/`8ddd…`/`7670…`，`ghostty/a07-waiver.md`） |
| A10 | PASS | `parallel-*-p{0,1}`、`lifecycle-*`（new）、`lifecycle-replay-*` 双宿主 PASS；joint/parallel JSON 含候选双 hash 与 resolution |
| registry 发布 | NOT-RUN | 待用户授权；npm `latest=1.2.7` 已被占用，候选以 1.2.8 发布；pi-ui 0.10.2 未发布 |

## 候选产物

| 包 | 版本 | SHA256 |
|---|---|---|
| `@jackice/pi-ui` | 0.10.2 | `7670bf733b0b56e64c58d1ec6d1e72b8b31d330989cfa413193757d25b0845ec` |
| `@jackice/pi-tool-ui` | 1.2.8 | `50ba374cb8063de53327ebe17e8f4b21c641ef9d573f1290ce9669801ce21f23` |

- `@jackice/pi-tool-ui` entry：`dist/index.js` = `8ddd6361e68f8ac040886b2db4ff523d6dcf5c472defd8e4580af1212d23765f`（与 tarball 内 entry 一致）。
- 隔离安装：`/tmp/pi-h4-128`（1.2.8 + 0.10.2）。

## 重跑脚本（双宿主，除注明外均 PASS）

- `card-layout-matrix.py`（strict=1，40/80/120/160/240 × P0/P1 × real/flip）
- `ecosystem-joint.py`（90 例/宿主）
- `card-layout-lifecycle.py`（`PI_LIFECYCLE_MODE=new` 与 `replay`）
- `card-layout-parallel.py`、`card-layout-fault.py`、`card-layout-fallback.py`、`card-layout-owned-fault.py`、`card-layout-mouse.py`、`card-layout-click-compare.py`
- `viewport-package-smoke.py`（`PI_TOOL_UI_TARBALL`/`PI_UI_TARBALL` 固定候选，按宿主分别输出）
- `rollback-drill.py`
- `layout-ab.py`（runs=30）、`consumer-perf.py`（runs=35/warmup=5）
- `layout-history-heap.mjs` × A0(0.10.1)/A1(0.10.2) × omp/legacy，各 3 次取中位数（delta < 0.01 MiB）
- A07：Ghostty 1.4.0 加载 `/tmp/pi-h4-128` 安装的 1.2.8 直连与 tmux 截图（`ghostty/report.json`）

## 未闭合项

- spec/code reviewer 签署：PENDING（未伪造 PASS）。
- registry：未发布；`pi-tool-ui` 1.2.7 已被占用，候选 1.2.8 待发布授权；`pi-ui` 0.10.2 未发布。
- `pi-tool-ui/package-lock.json` 与 `pi-ask`/`pi-subagents` 的 bun lock 需发布后重生成。
- 源码树 dirty，manifest 的 commit/tree 不能完整描述被测源码。
- `bash-abort.py` 在 Pi 1.8 下 approval-gate 未出现 `navigate` 标记，仍需单独核对 gate 兼容性（本候选未涉及 gate 变更）。
- 第七轮证据刷新仅覆盖 A05/A06/A07/joint/parallel/package-smoke/heap；reviewer 签署仍 PENDING，不据此放行 A-LAYOUT-READY。

## 回滚参考

- 配置级：单工具关闭、全局关闭、移除 package、损坏 package 失败后恢复，1.2.8 双宿主 PASS。
- 包级：候选 tarball 安装可启动；production 回滚到 1.2.5/0.9.2 可启动；settings/session 不改写。
- 源码级：独立 revert，不强推。
