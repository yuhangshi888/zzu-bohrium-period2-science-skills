# 科研装置与技术路线图

## 好任务

先分清装置连接与技术路线。装置按介质流向、供能、测量信号和控制反馈分层。技术路线按输入、步骤、决策条件、交付物组织。原文没给的接口、连接和工作参数保留为待确认项。

## 好作品

用 title、groups、nodes、edges。节点须有 id、label、refs。边须有 id、source、target、kind、label、refs。物料、信息、能量、反馈与时序用 flow、information、energy、feedback、temporal。source_port 与 target_port 只控制图上方位，真实接口名分别用 outlet 和 inlet。可在 symbols 里按节点 ID 选 inlet、cell、gauge、filter、board 等符号。按原文独立列出 runs，每条含 label、kind、有序节点 nodes 和边 ID 序列 via。分支分别列。真实流路和时序不要合成同一条。

原稿只需局部修订时，保持原画布和原对象，使用 `edit_source` 和 `edits`。每项用真实 id、expect_text、text 或 replace_fragment 的 old 和 new、refs。属性更改用 expect_attributes 和 attributes。序列化后检查 figure-map.json 中 scope_check 的差异。数值变动要从数据同步重算位置、标记、图例和索引。

## 好效果

同一光学装置图新增两条独立的有向路径说明。核对了入口、光学池、过滤器的连续性和压力信号的独立终点。交换边顺序及把信号当作物料两种错误均被发现。

另用一个含样式的自编 SVG 只改数字片段。16 个元素里 15 个完全一致，剩余元素只改变文字。单独移动其他标题会触发差异检查。比较范围为 XML 元素、属性、文本与顺序，文字变更后的视觉宽度仍需检查。

上述对照仅用自编输入比较前后两版。正式案例的完成度和相对基础 Agent 的增益由实际运行决定。
