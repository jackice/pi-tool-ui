# Pi 宿主卡片布局契约（H0 证据）

来源：`tests/pty/card-layout-matrix.py`、`card-layout-provider`、`card-layout-pad.py` 的实测输出。
基线 commit 与 tree 见 `baseline.json`；本文只记录可复现事实。

## 1. 宿主与包身份

| 宿主 | 二进制 | pi-coding-agent | pi-tui | cli-runtime SHA256（前 16） |
|---|---|---|---|---|
| Pi 1.7.0 | `/Users/jackice/.local/share/pi-h0/pi-1.7.0/node_modules/.bin/pi` | 1.7.0 | 1.7.0 | `9670d388c463a76c` |
| Pi 1.8.0 | `/Users/jackice/.local/share/pi-h0/pi-1.8.0/node_modules/.bin/pi` | 1.8.0 | 1.8.0 | `3f776d3eeba2e13e` |

两套宿主均为隔离 npm 安装，lockfile SHA256 记录在 `baseline.json`。扩展运行时解析到 `pi-tool-ui` 源码入口与 `$HOME/.pi/agent/npm/node_modules/@jackice/hashline` 0.1.2；`hashline` 依赖的 `@oh-my-pi/*` 由 fixture 复制。

## 2. 几何合同（实测）

测试方式：同一会话按 read → bash → write → edit → hashline 顺序执行；`outputPad` 通过 `settings.json` 设置；终端列宽 40/80/120/160/240；每例读取最终 pyte 屏幕。

| 观察项 | 1.7.0 | 1.8.0 | 结论 |
|---|---|---|---|
| `context.outputPad` | 与设置一致（0/1） | 与设置一致（0/1） | callback 真值可用 |
| self renderer 收到的宽度 | 终端整宽 W | 终端整宽 W | 外层 inset 必须由扩展自行应用 |
| default renderer 收到的宽度 | W-2P | W-2P | 宿主 Box 已扣 outputPad，扩展不得再扣 |
| `outputPad` 合法值 | 0/1 | 0/1 | 设置 schema 为字面量联合 |
| 原始 `read` Shell | default | default | OMP 转为 self |
| 原始 `bash` Shell | default | default | OMP 转为 self |
| 原始 `write` Shell | default | default | OMP 转为 self |
| 原始 `edit` Shell | **self** | **self** | 与计划 ADR-03 “Native Edit default” 不符 |
| 原始 `hashline` Shell | default | default | OMP 强制 self |

OMP 启用后的实际 Shell（两个宿主一致）：read/bash/write/edit/hashline 全部为 self。

### P=1 的实际边框列（W=120，真实 Shell 来源）

| 工具 | 左/右边框 | 是否符合统一目标 |
|---|---|---|
| Read | 1 / 118 | 是 |
| Bash | 1 / 118 | 是 |
| Write | 1 / 118 | 是 |
| Edit | 0 / 119 | **否** |
| Hashline | 0 / 119 | **否** |

P=0 时五工具均为 0 / W-1。合成翻转矩阵（`scenario=flip`）显示：把 read/bash/write/hashline 的原始 Shell 翻成 self 后，卡片落到 0 / W-1；把 edit 翻成 default 后，宿主 Box 输出 1 / W-2。说明差异来自扩展未对 self 路径应用 outputPad，而不是宿主几何。

## 3. 槽位时序（实测）

- 每个工具均先出现 `render-call`，后出现同工具的 `render-result`；不存在 result 先于 call。
- Read 首帧 call 渲染 1 行；result 到达后 call 再次渲染为 0 行，result 输出 9 行。
- Bash/Write/Edit/Hashline 在结果到达后 call 渲染 0 行，result 独占可见 surface。
- 所有 callback 与 render 观测到的 `outputPad` 均等于设置值；没有注册时冻结的旧值。

## 4. 动态 outputPad（0 → 1 → 0）

`card-layout-pad.py` 通过公开设置文件 + `/reload` 驱动三个 Bash 调用：

| 阶段 | 设置 | callback 实测 | 屏幕边框 |
|---|---|---|---|
| phase1 | 0 | 0 | 0 / 99（W=100） |
| phase2 | 1 | 1 | 1 / 98 |
| phase3 | 0 | 0 | 0 / 99 |

两个宿主结果一致。`/reload` 之后，**历史卡片在最终屏幕上退化为原生纯文本行**（边框消失），仅最新调用保留卡片外观；这是宿主 reload 重放行为，H4 A03/A10 必须按此事实设计断言，不能要求历史卡片在 reload 后仍保留自定义边框。

## 5. 基线与脚本适配

| 检查 | 结果 |
|---|---|
| pi-ui frozen install / typecheck / build / 269 unit + 71 compat + 74 viewport | PASS |
| pi-tool-ui npm ci / typecheck / lint / 111 unit / build | PASS |
| `card-layout-matrix.py` 双宿主 × 5 宽度 × P=0/1 × real/flip | PASS（40 例，结构断言） |
| `card-layout-pad.py` 双宿主 | PASS |
| `headless-ab.py` 双宿主 | PASS |
| `rpc-ab.py` 双宿主 | PASS |
| `read-show-images.py` 双宿主 | PASS |
| `export-parity.py` | NOT-RUN：缺少旧 `hashline-diff` fixture；已改为显式 `PI_OLD_EXTENSION` / `PI_HASHLINE_FIXTURE` / `PI_LIBRARY_FIXTURE` |

版本门禁已改为 `PI_EXPECT_VERSION`（显式期望值）+ 1.7.0/1.8.0 允许集合；不再硬编码 1.6.0。

## 6. 需要计划修订的事实

1. **ADR-03 的 Native Edit 前提错误**：Pi 1.7.0/1.8.0 的 builtin edit 均声明 `renderShell: "self"`。因此 “Native Edit 保持 default” 的实现不可达；要么接受 self 并在扩展侧补 outputPad inset，要么显式改为 default 并承担宿主纵向 padding 变化。H0 建议采用前者，保留现有 self 纵向语义。
2. **Hashline 与 Edit 在 P=1 缺失 inset**：现有代码只对 bash/write/read 的 default→self 转换加 Box；edit/hashline 的 self surface 未应用 outputPad。
3. **`/reload` 历史退化**：reload 后历史工具消息不再经过扩展 renderer，A03 的“历史也应用新 pad”无法按原描述断言。
4. **合成翻转矩阵可用**：observer/provider 双层 resolver 能同时记录原始 Shell 与最终 Shell；provider 位于 pi-tool-ui 内层，可在其决策前合成相反 Shell。

## 7. 未完成/未验证

- 原始 default/self 的 fallback 异常、空结果、诊断与鼠标展开：H2/A05。
- Read 图片与 Kitty/tmux passthrough 的真实终端：H4 A07。
- 1.7/1.8 之外的宿主：不在本计划。
- `export-parity.py` 旧 fixture 缺失，未运行。
