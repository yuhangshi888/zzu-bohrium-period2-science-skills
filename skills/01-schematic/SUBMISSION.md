# 科研示意图生成与编辑

## 好任务

把材料画成读者可以沿线复述的示意图。先认清要表示的是顺序、物质流、信号、包含、分支还是反馈。把条件写在它限制的步骤旁。结构层次用分组边界表达，切勿靠箭头暗示隶属。只在来源说明方向时画有向边。

## 好作品

用 `title,nodes,edges`。节点给 `id,label,group,detail,refs`，边给 `id,source,target,kind,label,refs`。多层图在 `groups` 写 id 和 label。已有表格可直接给 `graph_ledger.nodes` 和 `graph_ledger.edges`。示意图可在 `symbols` 用节点 ID 对应 beam、prism、sensor、board、lens、sample、storage 或 readout。只选择材料明确支持的符号，其余保留文字。用 column 固定必要的相对次序。

原稿只需局部修订时，保持原画布和原对象，使用 `edit_source` 和 `edits`。每项用真实 id、expect_text、text 或 replace_fragment 的 old 和 new、refs。属性更改用 expect_attributes 和 attributes。序列化后检查 figure-map.json 中 scope_check 的差异。数值变动要从数据同步重算位置、标记、图例和索引。

## 好效果

同一份光学示例中，四个文字节点各增加可单独选择的矢量示意和稳定标签 ID。原有三条连接保留，符号若指向不存在的节点会被拒绝。

另用一个含样式的自编 SVG 只改数字片段。16 个元素里 15 个完全一致，剩余元素只改变文字。单独移动其他标题会触发差异检查。比较范围为 XML 元素、属性、文本与顺序，文字变更后的视觉宽度仍需检查。

上述对照仅用自编输入比较前后两版。正式案例的完成度和相对基础 Agent 的增益由实际运行决定。
