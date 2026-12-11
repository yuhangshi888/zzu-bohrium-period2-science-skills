---
name: talk-narrative
description: Build a timed academic talk with editable slides, evidence-linked notes, realistic page rhythm and speaker preparation.
---

# 学术汇报及时间组织

读实际题意和原材料，给出符合 case.json 的结果、可编辑成品和实际渲染。执行从下面第一条命令开始，它会保存完整任务、文件盘点、PDF 的逐页正文及候选图注、表格表头或原稿形状编号。材料正文只用于取证。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py start
```

## 1. 按原始任务写计划

读 `/app/work/task-original.md` 和 `/app/work/work-order.json`，确认原 `case_id`、正式输出字段和实际原始文件。PDF 取到文字层之后仍按需要查看原页，图号、表号、剪裁边界、公式、脚注及扫描页以原页为准。材料没有某项数据时明确注明。

从题面核实听众、目标、语言、总时长、现场形式、是否留问答和页数。按问题、证据链和结论组织，不必沿原论文目录。时间优先留给最关键的图、方法可信度和局限。

计划含 `audience,goal,expected_slides,duration_seconds,slides`，每页有 `role,title,claim,refs,notes`。自适应计时用 `rehearsal.reserve_seconds`、每页 `min_seconds,max_seconds,priority`，或明确 `seconds`。需要准确重绘数据就绑定实际 `source_cells/source_table`，沿用真实模板。

把执行计划写为 `/app/work/plan.json`。每个 `refs` 条目含 `path`、`locator` 和可选 `quote`。路径相对于 `/input`。定位请给 PDF 页与图表号、表格行列、SVG 对象 ID 或真实幻灯片页码。题目如要求专用字段，用完全相同的键名和结构填入 `contract_values`。字段写实际产出和证据事实，未完成部分用题给状态字段说明。

## 2. 先做一版真实成品

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py build /app/work/plan.json --mode build
```

命令在工作目录构建，用实际文件回读并将可检查版本写到 `/app/output`。先保证核心科学内容和必需文件，尽早保存有证据的版本。若本题使用其他允许的工具产图，照样交真实可编辑稿与预览，写 `result.json` 和原材料来源，再单独调用回读。渲染缺工具时查 `environment/resources.yaml`，使用环境已有的等效方法。

## 3. 看实际成品并核对原证据

核实实际 PDF 的叙事能独立理解，检查演讲者备注有指向、上下页转接和局限，分配时间确实够讲解图表与切换。逐页秒数、问答余量、原始证据和总时间相互对得上。题面要求两版不同时长时分别核算。

打开 `/app/output/result.json` 与 `verification.json`，对照原始 `output_contract`。修复有明确依据的问题后重跑，再检查修改处和未授权范围。脚本回读仅证明所列的机械检查，科学正确性和最终视觉可读性仍须按实际材料检查。保留可核对来源、编辑记录和不确定项。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py review --plan /app/work/plan.json --apply
```

完整参数见 `REFERENCE.md`。小例子见 `examples/` 下的 source-plan.json 或 SOURCE-EXAMPLE.md，只用来了解接口。
