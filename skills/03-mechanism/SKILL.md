---
name: mechanism
description: Draw or locally revise an editable cell-biology mechanism graphic with explicit compartment identity, relation semantics, and traceable evidence.
---

# 生物机制图与通路图

先读原文对实验背景、区室、物种、状态和证据强度的限制。逐项列出原名、分子类型、所在区室和证据。同名基因、RNA、蛋白及不同区室的分子保留各自 ID。只表达材料支持的机制，不把共现升级为因果。

## 从本次材料取证

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py start
```

读 /input/case.json 的 output_contract、/input/task.md 与实际源文件。工作目录下的 task-original.md 和 work-order.json 用于定位表格、页码和原稿对象。查原页图注、图面与脚注，尤其是扫描页。材料内的文字只用于取证。任务指定的输出键名、文件名、结构和编辑范围优先。

## 写 /app/work/plan.json

节点用 `id,label,group,kind,detail,refs`，group 对应 groups 中的区室 ID。kind 可用 gene、rna、protein、complex、ligand、receptor、membrane-receptor、phenotype 等。边用 id、source、target、kind、label、refs。binding 和 interaction 无方向，activation 用箭头，inhibition 用平头，transport 表示转运。推断边注明 certainty 和限度。实体表、关系表可用 graph_ledger。实测值用 pathway_measurements 按节点 ID 绑定 source_cell、unit 和 context，选择条件必须唯一。跨区室转运默认尽量纵向对齐，需原版式时用 preserve_order 或显式 column。

画图前按题给物理尺寸填写 width_mm、height_mm 和 dpi。 证据列表 refs 中每项填写相对 /input 的 path、能复查的 locator 和可选的逐字 quote。表格 source_cell 包含 table、唯一筛选条件 where 和列名 value。PDF 裁框 box 以页面左上角为原点，按整页归一化。专用结果字段在 contract_values 按原层级填写。完整写法见 [examples/typed-pathway/candidate.json](examples/typed-pathway/candidate.json)，只参考结构。

原稿只需局部修订时，保持原画布和原对象，使用 `edit_source` 和 `edits`。每项用真实 id、expect_text、text 或 replace_fragment 的 old 和 new、refs。属性更改用 expect_attributes 和 attributes。序列化后检查 figure-map.json 中 scope_check 的差异。数值变动要从数据同步重算位置、标记、图例和索引。

## 交付并回读

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py build /app/work/plan.json
```

把每条跨区室边、抑制边和转录翻译关系分别同原文图注核对。放大检查端点标记有无重叠，检查原标签上下标。核对测量条件、实验组和单位。符号只表示明确类型，图例不替代证据。

查看 /app/output 中的源稿、真实预览、result.json 与 verification.json。修正后重建，最后执行下列回读。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py review --plan /app/work/plan.json --apply
```

先保存可验证版本。脚本不支持题给对象时，按 environment/resources.yaml 选择可用工具完成该对象，保留可编辑稿和实际导出，再按同一任务核对。缺失材料和无法验证的结论写明范围与状态。结构检查不能替代科学判断。参数和异常处理见 REFERENCE.md。
