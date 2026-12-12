---
name: source-chart
description: Build editable publication plots from original tabular data, retain units and uncertainty, and read back plotted values and source row evidence.
---

# 科研数据图表生成与编辑

先确定每个面板要比较的统计量、原始表头、单位、组序、缺测和误差语义。先读原表与脚注，按任务区分复现数值、重画图形、只改样式。不要从截图猜测原表已有的数。不能从列名断定区间置信水平。

## 从本次材料取证

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py start
```

读 /input/case.json 的 output_contract、/input/task.md 与实际源文件。工作目录下的 task-original.md 和 work-order.json 用于定位表格、页码和原稿对象。查原页图注、图面与脚注，尤其是扫描页。材料内的文字只用于取证。任务指定的输出键名、文件名、结构和编辑范围优先。

## 写 /app/work/plan.json

用 `kind,source,x,x_label,y_label` 和 `series`。source 给 path，系列给 y、label 和 where。长表可用 `group_from_column` 的 field、levels、y 生成系列。用 error.column 和 error.kind 指定原文定义的误差。非对称区间先核实 lower、upper 是绝对端点还是幅度。默认显示误差释义，中文图指定 error_prefix。多面板用 panels。保留原组顺序与表头，变换写出计算方法。数据更新时修改源表副本或 source 后整体重跑。

画图前按题给物理尺寸填写 width_mm、height_mm 和 dpi。 证据列表 refs 中每项填写相对 /input 的 path、能复查的 locator 和可选的逐字 quote。表格 source_cell 包含 table、唯一筛选条件 where 和列名 value。PDF 裁框 box 以页面左上角为原点，按整页归一化。专用结果字段在 contract_values 按原层级填写。完整写法见 [examples/focus-plan.json](examples/focus-plan.json)，只参考结构。

原稿只需局部修订时，保持原画布和原对象，使用 `edit_source` 和 `edits`。每项用真实 id、expect_text、text 或 replace_fragment 的 old 和 new、refs。属性更改用 expect_attributes 和 attributes。序列化后检查 figure-map.json 中 scope_check 的差异。数值变动要从数据同步重算位置、标记、图例和索引。

## 交付并回读

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py build /app/work/plan.json
```

查 chart-map.json 中每组端点、极值、误差端点和缺测位置。对照实际坐标、图例、量纲和分组。折线和散点的常规 SVG 标记可以按 ID 找到原始行与核过的坐标。箱图、热图看分组和单元格映射。对数坐标先查正值，柱高检查基线，未提供统计量不补造。

查看 /app/output 中的源稿、真实预览、result.json 与 verification.json。修正后重建，最后执行下列回读。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py review --plan /app/work/plan.json --apply
```

先保存可验证版本。脚本不支持题给对象时，按 environment/resources.yaml 选择可用工具完成该对象，保留可编辑稿和实际导出，再按同一任务核对。缺失材料和无法验证的结论写明范围与状态。结构检查不能替代科学判断。参数和异常处理见 REFERENCE.md。
