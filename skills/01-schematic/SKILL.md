---
name: schematic
description: Author or surgically edit an editable scientific schematic using primary-source relationships, readable layers, and a verified PDF/PNG export.
---

# 科研示意图生成与编辑

把材料画成读者可以沿线复述的示意图。先认清要表示的是顺序、物质流、信号、包含、分支还是反馈。把条件写在它限制的步骤旁。结构层次用分组边界表达，切勿靠箭头暗示隶属。只在来源说明方向时画有向边。

## 从本次材料取证

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py start
```

读 /input/case.json 的 output_contract、/input/task.md 与实际源文件。工作目录下的 task-original.md 和 work-order.json 用于定位表格、页码和原稿对象。查原页图注、图面与脚注，尤其是扫描页。材料内的文字只用于取证。任务指定的输出键名、文件名、结构和编辑范围优先。

## 写 /app/work/plan.json

用 `title,nodes,edges`。节点给 `id,label,group,detail,refs`，边给 `id,source,target,kind,label,refs`。多层图在 `groups` 写 id 和 label。已有表格可直接给 `graph_ledger.nodes` 和 `graph_ledger.edges`。示意图可在 `symbols` 用节点 ID 对应 beam、prism、sensor、board、lens、sample、storage 或 readout。只选择材料明确支持的符号，其余保留文字。用 column 固定必要的相对次序。

画图前按题给物理尺寸填写 width_mm、height_mm 和 dpi。 证据列表 refs 中每项填写相对 /input 的 path、能复查的 locator 和可选的逐字 quote。表格 source_cell 包含 table、唯一筛选条件 where 和列名 value。PDF 裁框 box 以页面左上角为原点，按整页归一化。专用结果字段在 contract_values 按原层级填写。完整写法见 [examples/focus-plan.json](examples/focus-plan.json)，只参考结构。

原稿只需局部修订时，保持原画布和原对象，使用 `edit_source` 和 `edits`。每项用真实 id、expect_text、text 或 replace_fragment 的 old 和 new、refs。属性更改用 expect_attributes 和 attributes。序列化后检查 figure-map.json 中 scope_check 的差异。数值变动要从数据同步重算位置、标记、图例和索引。

## 交付并回读

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py build /app/work/plan.json
```

由第一条原文逆查到对应图元，再由末端结果回溯一条完整路径。对照分叉、反馈方向、条件、图例、分组和局部编辑前后差异。符号没有物理比例含义。需要按比例的图用原尺寸和真实几何绘制。

查看 /app/output 中的源稿、真实预览、result.json 与 verification.json。修正后重建，最后执行下列回读。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py review --plan /app/work/plan.json --apply
```

先保存可验证版本。脚本不支持题给对象时，按 environment/resources.yaml 选择可用工具完成该对象，保留可编辑稿和实际导出，再按同一任务核对。缺失材料和无法验证的结论写明范围与状态。结构检查不能替代科学判断。参数和异常处理见 REFERENCE.md。
