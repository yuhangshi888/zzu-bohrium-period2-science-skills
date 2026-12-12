# 生物机制图与通路图

## 好任务

先读原文对实验背景、区室、物种、状态和证据强度的限制。逐项列出原名、分子类型、所在区室和证据。同名基因、RNA、蛋白及不同区室的分子保留各自 ID。只表达材料支持的机制，不把共现升级为因果。

## 好作品

节点用 `id,label,group,kind,detail,refs`，group 对应 groups 中的区室 ID。kind 可用 gene、rna、protein、complex、ligand、receptor、membrane-receptor、phenotype 等。边用 id、source、target、kind、label、refs。binding 和 interaction 无方向，activation 用箭头，inhibition 用平头，transport 表示转运。推断边注明 certainty 和限度。实体表、关系表可用 graph_ledger。实测值用 pathway_measurements 按节点 ID 绑定 source_cell、unit 和 context，选择条件必须唯一。跨区室转运默认尽量纵向对齐，需原版式时用 preserve_order 或显式 column。

原稿只需局部修订时，保持原画布和原对象，使用 `edit_source` 和 `edits`。每项用真实 id、expect_text、text 或 replace_fragment 的 old 和 new、refs。属性更改用 expect_attributes 和 attributes。序列化后检查 figure-map.json 中 scope_check 的差异。数值变动要从数据同步重算位置、标记、图例和索引。

## 好效果

相同的自编通路有 12 个实体、11 条关系。示意图宽度从 2661 缩至 2003 个 SVG 单位，分别编码同名基因、转录本和蛋白。30 分钟的实际单元格给出 1.20 倍。错误的预期值和匹配多行的选择均被拒绝。

另用一个含样式的自编 SVG 只改数字片段。16 个元素里 15 个完全一致，剩余元素只改变文字。单独移动其他标题会触发差异检查。比较范围为 XML 元素、属性、文本与顺序，文字变更后的视觉宽度仍需检查。

上述对照仅用自编输入比较前后两版。正式案例的完成度和相对基础 Agent 的增益由实际运行决定。
