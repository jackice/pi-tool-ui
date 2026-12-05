# A06 鼠标点击验证（最终）

结论：双宿主 PASS。

## 实测

`tests/pty/card-layout-click-compare.py` 使用 60 行 Bash 输出：

| 场景 | 内容点击后 |
|---|---|
| native default（不加载 pi-tool-ui） | 展开，出现大量 `LINE_` 行 |
| 整组 fallback（owned BashView 强制抛错） | 展开，`expanded` 由 group 本地切换 |
| padding 左键 | 屏幕不变，不展开 |

结果：Pi 1.7.0 / 1.8.0 均 `native=true, group=true`。

## 实现要点

- `MouseRegion` 的展开回调只挂在 result 槽；整组 fallback 时 result 槽为空，内容在 call 槽。
- group 在 `press` 时记录鼠标目标并切换本地 `expanded`，随后的合成 `click` 不重复切换；无 press 的宿主则由 `click` 切换。
- `expanded` 通过 `factory(expanded)` 重新调用原始 result renderer（同时覆盖 `options.expanded` 与 `context.expanded`），并请求宿主重渲染。
- `groupResultHidden` 同时接受外宽 W 与 Box 内宽 W-2M，避免 result 槽在 inset 内宽下重复输出。
- padding 左键只 `handled`，不切换。

## 单测

`tests/unit/fallback-group.test.ts`：

- press 切换、合成 click 不重复；
- padding 点击不切换；
- 宽度变化重建 Box；
- result 槽按内外宽隐藏。
