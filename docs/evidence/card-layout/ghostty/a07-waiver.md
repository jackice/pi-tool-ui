# A07 上游豁免申请（tmux 图片）

- 直连 Ghostty：PASS，Kitty APC 渲染为光栅（report.json / direct-ghostty.png）。
- Ghostty + tmux：Pi 1.7/1.8 在 TMUX 环境按设计返回 images:null，不发送图像 APC；不是 pi-tool-ui 布局缺陷。
- tmux DCS 转发已由 tmux-image-passthrough 合成 PTY 验证。
- 结论：A07 tmux 子项申请 KNOWN-UPSTREAM 豁免；不伪造 PASS，计划 owner 已于 2026-12-05 接受。
