# 科研数据图表生成与编辑

## 好任务

先确定每个面板要比较的统计量、原始表头、单位、组序、缺测和误差语义。先读原表与脚注，按任务区分复现数值、重画图形、只改样式。不要从截图猜测原表已有的数。不能从列名断定区间置信水平。

## 好作品

用 `kind,source,x,x_label,y_label` 和 `series`。source 给 path，系列给 y、label 和 where。长表可用 `group_from_column` 的 field、levels、y 生成系列。用 error.column 和 error.kind 指定原文定义的误差。非对称区间先核实 lower、upper 是绝对端点还是幅度。默认显示误差释义，中文图指定 error_prefix。多面板用 panels。保留原组顺序与表头，变换写出计算方法。数据更新时修改源表副本或 source 后整体重跑。

原稿只需局部修订时，保持原画布和原对象，使用 `edit_source` 和 `edits`。每项用真实 id、expect_text、text 或 replace_fragment 的 old 和 new、refs。属性更改用 expect_attributes 和 attributes。序列化后检查 figure-map.json 中 scope_check 的差异。数值变动要从数据同步重算位置、标记、图例和索引。

## 好效果

同表四个点逐个对照 SVG 坐标。图上增加标准差说明，独立更改单站一行 1.1 为 1.3 后，点位和绑定数值同步更新。删去误差含义时拒绝绘图。

另用一个含样式的自编 SVG 只改数字片段。16 个元素里 15 个完全一致，剩余元素只改变文字。单独移动其他标题会触发差异检查。比较范围为 XML 元素、属性、文本与顺序，文字变更后的视觉宽度仍需检查。

上述对照仅用自编输入比较前后两版。正式案例的完成度和相对基础 Agent 的增益由实际运行决定。
