# 从论文制作学术 PPT

## 好任务

通读论文与补充材料，先列研究问题、对照设计、主要结果、反例与限制及各自出处。按听众与时长选择少数真正支撑结论的图表。每页题名给出该页可以证明的判断，正文用图表或少量证据支持。保留作者的限定和不确定性。

## 好作品

用 template、audience、goal、expected_slides、duration_seconds、slides。每页给 title、claim、role、refs、notes。图用 figure 的 path、page、box、caption、refs。可编辑图表用 chart.categories、series[].source_cells，类别对应源表条件时设 category_field 防止错序。少量点可设 point_labels 为 true。表格用 table.source_table。正常页自动汇总关键出处至页脚与备注，模板禁止新页脚时设 source_footer 为 false。完整定位仍须保留。

给定母版时使用原生布局。若要求局部改已有稿，明确选择 `--mode edit` 并按 REFERENCE.md 用 start_deck 和指定编辑操作。迁移母版才选 adapt。保留未授权改动的页面、正文、媒体和备注。

## 好效果

同一套模板和论文材料的三个页面都能在导出 PDF 查到证据定位。原生图表的四个数据标签与表格原值逐项一致。把类别顺序反过来、保持来源条件不变会触发拒绝。

重新读取 PPTX 的原生对象和备注，核对了 PDF 页数与三个页面预览。不同版本的渲染器可能替换字体，交付前仍需检查。

上述对照仅用自编输入比较前后两版。正式案例的完成度和相对基础 Agent 的增益由实际运行决定。
