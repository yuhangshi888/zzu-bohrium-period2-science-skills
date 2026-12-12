# 论文图形摘要

## 好任务

让读者先看清比较对象及结论，再看条件和边界。先读原文主要结论、关键图表、对照和限制。标题保留结论的适用条件。突出一组能支撑主张的证据，舍去不影响理解的背景。

## 好作品

用 title、panels。每个面板有 id、role、title、claim、refs。可用 source_image 的 path、page、box、caption、refs 保留原图局部。四段式可设 composition 为 result-pair，顺序为 question、method、result、boundary，方法和结果并排。结果给 comparison.label、unit 和两项 values，各有 label 和 source_cell。若题意允许计算差值，且同源、同指标、除一个分组变量外条件全同，设 difference.group_by 为该列。程序按第一项减第二项计算。否则直接用 metric。保留原始误差含义和范围，禁止暗示统计显著性。

原稿只需局部修订时，保持原画布和原对象，使用 `edit_source` 和 `edits`。每项用真实 id、expect_text、text 或 replace_fragment 的 old 和 new、refs。属性更改用 expect_attributes 和 attributes。序列化后检查 figure-map.json 中 scope_check 的差异。数值变动要从数据同步重算位置、标记、图例和索引。

## 好效果

相同 520 nm 记录中，直接显示 1.1 dB、1.8 dB 和带方向的差值 −0.7 dB，旁边保留方法图，底部注明仅限台架。只将第二项换成 450 nm 时，程序拒绝计算。

另用一个含样式的自编 SVG 只改数字片段。16 个元素里 15 个完全一致，剩余元素只改变文字。单独移动其他标题会触发差异检查。比较范围为 XML 元素、属性、文本与顺序，文字变更后的视觉宽度仍需检查。

上述对照仅用自编输入比较前后两版。正式案例的完成度和相对基础 Agent 的增益由实际运行决定。
