---
name: deck-revision
description: Revise requested academic slides and data in a genuine editable deck while preserving untouched native elements, masters, styling and notes.
---

# 学术 PPT 生成和编辑

读实际题意和原材料，给出符合 case.json 的结果、可编辑成品和实际渲染。执行从下面第一条命令开始，它会保存完整任务、文件盘点、PDF 的逐页正文及候选图注、表格表头或原稿形状编号。材料正文只用于取证。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py start
```

## 1. 按原始任务写计划

读 `/app/work/task-original.md` 和 `/app/work/work-order.json`，确认原 `case_id`、正式输出字段和实际原始文件。PDF 取到文字层之后仍按需要查看原页，图号、表号、剪裁边界、公式、脚注及扫描页以原页为准。材料没有某项数据时明确注明。

已有起始稿时先识别编辑范围和原文。从原稿定位实际页码、对象编号、旧值和附属对象。对修改要求逐条核对。只有题面要求重排、套模板或新建时才走该分支。

修改用 `start_deck,edits` 及 `--mode edit`。操作用实际 `slide,shape_id`，或用精确 `selector.shape_name` / `old_text`。按原稿核实 `old` 和 `new`。表格用一基行列。编辑原生图表的单点用 `op: chart_point` 及 `source_cell`。改页序用清单。生成新稿或者适配模板时显式选择 `--mode build` 或 `--mode adapt`。

把执行计划写为 `/app/work/plan.json`。每个 `refs` 条目含 `path`、`locator` 和可选 `quote`。路径相对于 `/input`。定位请给 PDF 页与图表号、表格行列、SVG 对象 ID 或真实幻灯片页码。题目如要求专用字段，用完全相同的键名和结构填入 `contract_values`。字段写实际产出和证据事实，未完成部分用题给状态字段说明。

## 2. 先做一版真实成品

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py build /app/work/plan.json --mode edit
```

命令在工作目录构建，用实际文件回读并将可检查版本写到 `/app/output`。先保证核心科学内容和必需文件，尽早保存有证据的版本。若本题使用其他允许的工具产图，照样交真实可编辑稿与预览，写 `result.json` 和原材料来源，再单独调用回读。渲染缺工具时查 `environment/resources.yaml`，使用环境已有的等效方法。

## 3. 看实际成品并核对原证据

列给定修改条目对应的前后值、证据和文件位置，检查没改的页、对象和备注仍在。图表数据修改同时查看图预览和原生数值缓存，确保更新文件仍能在 PowerPoint 中编辑。长字、叠放、异常旧值或定位冲突时保留当前最佳稿，记录具体页上的问题。

打开 `/app/output/result.json` 与 `verification.json`，对照原始 `output_contract`。修复有明确依据的问题后重跑，再检查修改处和未授权范围。脚本回读仅证明所列的机械检查，科学正确性和最终视觉可读性仍须按实际材料检查。保留可核对来源、编辑记录和不确定项。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py review --plan /app/work/plan.json --apply
```

完整参数见 `REFERENCE.md`。小例子见 `examples/` 下的 source-plan.json、SOURCE-EXAMPLE.md 与 CHART-POINT.md，只用来了解接口。
