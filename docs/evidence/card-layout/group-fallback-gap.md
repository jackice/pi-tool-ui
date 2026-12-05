# §5.1 整组 fallback 缺口（阻断 A-LAYOUT-READY）

## 现状

`effective=self`、`original=default` 的工具在自有卡片失败时，Bash/Read/Write 通过
`createDownstreamFallback` 按槽回退原始组件；Hashline/Edit 在模型不可解析时直接返回原始
`renderResult`。两者都**没有**计划要求的整组组合：

- 没有 call 槽 `Box(M,1)` 同时容纳原始 call+result；
- result 槽没有在 call 槽已输出整组后返回 `[]`；
- 没有上下各一行状态背景；
- 没有 padding 左键拦截，宿主会在 padding 上展开。

因此 A05 的“原始 default 组合由扩展 call 槽包装并与宿主原生 default 行序/背景一致”、
A06 的 padding 鼠标规则均无法通过。不得用“每个槽各套一层 Box”规避：计划已证明单槽方案在三类
边界（单槽有内容、双槽为空、分槽背景）与原生行序不一致。

## 实现前置条件

1. 为每次调用建立 group 状态：`originalCall`、`originalResult`、`preparedWidth`、`claimedWidth`。
2. 宿主时序已由 H0 证实：call callback → result callback → 组件 `render(width)`。因此 result
   callback 可以在首帧 render 前写入 `originalResult`。
3. call 槽 render 时若存在 fallback result 且未被其他宽度占用：
   - 新建/复用 `Box(M,1,statusBg)`；
   - 依次加入原始 call 子组件与原始 result 子组件；
   - 输出行后记录 `claimedWidth=W`；
   - result 槽同宽返回 `[]`。
4. 若 result 槽先独立渲染（HTML collapsed/expanded 或异步顺序），仍输出原始 result，不追加 call。
5. 纯媒体 result（Read 图片）不进入文本 Box，保持宿主 media 行为。
6. padding 鼠标：只拦截 box 的上下背景行与左右 padding 左键，返回 `{handled:true}`；内容点击仍交给宿主展开。
7. 退出 fallback（新 generation、owned card 恢复、主题/宽度变化）时，必须让旧子组件同时失效，
   不能继续接收鼠标或 invalidate。

## 验收

- 单元：真实 Pi `Box`；原始 default 的 call+result 行序、上下背景、子宽、空槽、`[]` vs `[""]`、
  同键不重试、鼠标 padding/content 分流。
- PTY：Bash/Read/Write/Hashline 各注入一次 owned 失败，断言 call 槽只出现一次整组、result 槽为空、
  与同版原生 default 的模式对照一致；A06 padding 点击不展开、内容点击展开。
- 该实现完成前，`layout-ready.json` 必须保持 `BLOCKED`，B-F4 不得消费。

## 建议决策

保留本缺口为阻断项，先按上述状态机实现并跑 A05/A06；不要通过改变 ADR-03 的 Shell 选择或
降低断言来“通过”验收。
