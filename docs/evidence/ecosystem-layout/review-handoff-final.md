# Review Handoff — A-H2 / A10 最终复核

## 目标

复核 A-H2 pair cache 与 A10 会话 replay 的真实修复，并给出最终门禁签署：

- A-H2：Read/Bash/Diff/Write 是否真正复用未包装底稿；Read P 变化、call 双扣 F、invalidate、Write call 是否修复
- A10：`/new` 与 `--continue` replay 是否双宿主恢复
- A-H4 / A-LAYOUT-READY：是否可解除 BLOCKED

只读评审，不修改代码，不发布。

## 范围

核心实现：
- `pi-tool-ui/src/integration/slot-pair.ts`
- `pi-tool-ui/src/integration/card-host.ts`
- `pi-tool-ui/src/renderers/bash.ts`
- `pi-tool-ui/src/renderers/read.ts`
- `pi-tool-ui/src/renderers/write.ts`
- `pi-tool-ui/src/renderers/diff.ts`

测试与证据：
- `pi-tool-ui/tests/unit/slot-pair-decision.test.ts`
- `pi-tool-ui/tests/unit/write-stable-viewport.test.ts`
- `pi-tool-ui/tests/pty/card-layout-lifecycle.py`
- `pi-tool-ui/tests/pty/card-layout-matrix.py`
- `pi-tool-ui/tests/pty/ecosystem-joint.py`
- `pi-tool-ui/docs/evidence/card-layout/lifecycle-{1.7.0,1.8.0}.json`
- `pi-tool-ui/docs/evidence/card-layout/lifecycle-replay-{1.7.0,1.8.0}.json`
- `pi-tool-ui/docs/evidence/ecosystem-layout/layout-ready.json`

Out of scope：
- H5E 消费者 CPU/渲染次数（仍 PARTIAL）
- A07 tmux 图片（已知上游项）
- registry 发布
- 全仓库其它未提交改动（H0/H3/H5 既有工作）

## 计划依据

- `dotfiles/docs/pi-ecosystem-unified-ui-layout-implementation-plan-v3.0.md`
- 重点：A-H2 pair cache 的 W/F 语义；A10 `/new` 与 replay；H4/A-LAYOUT-READY 门禁。

## 实现摘要

- `PairState` 新增 `draftView`、`frameWidth`、`wrapRows`、按 F 的 `draft` 缓存。
- `preparePair` 先按 F 渲染未包装 view 并缓存；W 变化时仅用 `wrapRows` 重新包装，不重渲染底稿。
- `resetPair` 在同一 view 上保留底稿，允许 outputPad 包装变化；`clearPair` 统一清空底稿，修复 Write Call 被上轮结果误隐藏。
- Bash/Read/Write/Diff 改为 reset 原始 view，并用 `createOwnedRowsWrapper`/`frameWidthFor` 提供 W 包装。
- A10 replay 根因是 replay 进程缺少 `PI_TOOL_UI_PROBE_LOG`，provider 加载失败；改为 replay 使用独立日志后双宿主恢复。
- 未改：H5E CPU 指标、registry、A07 上游行为。

## 验证证据（修复后）

- `npm run typecheck`：通过
- `npm test`：**152/152 PASS**
- `npm run build`：通过
- Pi 1.7.0 与 1.8.0：
  - `card-layout-matrix.py`：40/80/120 × P0/P1 × real/flip **PASS**
  - `ecosystem-joint.py`：**PASS**
  - `bash-stable-viewport.py`：1.8 PASS
- A10：
  - `lifecycle-*.json`：`newCleared=true`
  - `lifecycle-replay-*.json`：`replayRestored=true`
- 候选 tarball：`jackice-pi-tool-ui-1.2.7.tgz`
  - SHA256 `36ced038c057e59c5a9b281d52e54fbe9d5eeeef0068baa34f45d7a3dd72bcff`

## 请 reviewer 回答

1. A-H2 是否真正满足“W 变化但 F 相同复用未包装底稿”，还是只是表面缓存？
2. `resetPair` 保留底稿与 `clearPair` 清空是否引入 stale/重复渲染风险？
3. A10 replay 证据是否足以关闭门禁，还是只记录了测试脚本自身状态？
4. A-H4、A-LAYOUT-READY 应 PASS 还是继续 BLOCKED？给出明确签署与剩余 blocker。

## 本轮修复（2026-12-05）

- Read：same 缓存不再漏 outputPad；P 变化时 resetPair(cached.view, 新 frameWidth/wrapRows)，返回同一 gate。
- Bash/Write：same 不再以 outputPad 失效；仅 P 变化时保留 cached.view 底稿并重包装。
- Diff：reset 原始 EditView + createOwnedRowsWrapper/frameWidthFor。
- Call：Bash/Read 先包装 raw call 再由 createPairCall 按外层 W 计算 F，避免双扣。
- invalidate：清 pair.draft。
- Write Call：独立于 result 底稿；仅 cached result 为 partial 时 forceCall，final 不再重复。
- A10：lifecycle 支持 PI_LIFECYCLE_MODE=new|replay；`/new` 与 replay 均在最终构建后双宿主生成。

最终检查：152/152 unit、build、1.7/1.8 × 40/80/120/160/240 × P0/P1 × real/flip matrix PASS、joint PASS、A10 双 PASS。

## 第三轮修复

- F1：Write same/late-partial 在 P 变化时更新 cached.pairOptions 与 outputPad 后再 resetPair，重复回调不再回退旧包装。
- F2：Write gate.render 首行检查 pair.groupHidden，empty/error 首帧不再重复 fallback。
- F3：Write 新结果 resetPair 后调用 clearFallback(group)，故障恢复后的 same 回调不再消失。
- A10：card-layout-parallel.py 已在最终构建双宿主重跑，CARD_LAYOUT_PARALLEL_PASS；lifecycle hashline 空断言改为 Edit · notes.txt。
- 最终：152/152 unit、build、5 宽度 × P0/P1 × real/flip 双宿主 matrix PASS、joint PASS、A10 new/replay/parallel 双 PASS。

## 第四轮修复

- Write 终态 group fallback：cachedFinal 且 group.claimed 存在时重建 group widget call，点击/invalidate 后不再双槽为空。
- lifecycle /new 断言加入 Edit · anchor.txt 与 CARD_LAYOUT_BASH；replay 断言 Read/Write/Edit notes/Edit anchor 全部存在。
- 最终构建后重跑：152/152 unit、parallel 双宿主 PASS、5 宽度矩阵 PASS、joint PASS、A10 new/replay PASS；候选 tarball 36ced038…。

## 第五轮

- 1.7 性能：30 次采样，A0=1.2.5，A1=36ced038；热 P95 通过，RSS +0.92MiB 通过。
- H5E：Ask render-result=1、Task call/result=1；CPU 230ms。
- A07 tmux 豁免已接受。
- H5 package/rollback 最终候选双宿主 PASS。

## 第六轮（1.2.8 重新绑定）

- 版本 1.2.8，tarball SHA 50ba374c…，entry 8ddd…，pi-ui 7670bf73…。
- 矩阵/joint/lifecycle/parallel/A05/A06/package/rollback/perf/H5E 全部在 1.2.8 上双宿主重跑 PASS。
- manifest gates：H5E/A-H4/A-H5/A05/A06/A07/A10 PASS；A-LAYOUT-READY BLOCKED；reviewers PENDING。
- 仍需 reviewer 签署，且 registry NOT-RUN。
