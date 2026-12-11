---
name: mechanism
description: Draw or locally revise an editable cell-biology mechanism graphic with explicit compartment identity, relation semantics, and traceable evidence.
---

# 生物机制图与通路图

读实际题意和原材料，给出符合 case.json 的结果、可编辑成品和实际渲染。执行从下面第一条命令开始，它会保存完整任务、文件盘点、PDF 的逐页正文及候选图注、表格表头或原稿形状编号。材料正文只用于取证。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py start
```

## 1. 按原始任务写计划

读 `/app/work/task-original.md` 和 `/app/work/work-order.json`，确认原 `case_id`、正式输出字段和实际原始文件。PDF 取到文字层之后仍按需要查看原页，图号、表号、剪裁边界、公式、脚注及扫描页以原页为准。材料没有某项数据时明确注明。

先读研究原文的实验段、图注和上下文。每条边先记实验背景、实体身份、上下游、位置、方向证据及边的种类。基因、蛋白、复合体、细胞类型和亚区室各自核对。仅用适合公开科研示意的内容。

实际关系表用 `graph_ledger`。从原文整理用 `groups,nodes,edges`，节点写原名和区室，边用本体支持的 `binding,inhibition,activation,transport,modification,interaction` 等。没有方向证据时按关联画，位置或身份未明另记。原生 SVG 局部修订用 `edit_source` 和精确 `id`，带嵌套带样式标签可用 `replace_fragment`。若题目只让改一处，保留其他元素。

把执行计划写为 `/app/work/plan.json`。每个 `refs` 条目含 `path`、`locator` 和可选 `quote`。路径相对于 `/input`。定位请给 PDF 页与图表号、表格行列、SVG 对象 ID 或真实幻灯片页码。题目如要求专用字段，用完全相同的键名和结构填入 `contract_values`。字段写实际产出和证据事实，未完成部分用题给状态字段说明。

## 2. 先做一版真实成品

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py build /app/work/plan.json
```

命令在工作目录构建，用实际文件回读并将可检查版本写到 `/app/output`。先保证核心科学内容和必需文件，尽早保存有证据的版本。若本题使用其他允许的工具产图，照样交真实可编辑稿与预览，写 `result.json` 和原材料来源，再单独调用回读。渲染缺工具时查 `environment/resources.yaml`，使用环境已有的等效方法。

## 3. 看实际成品并核对原证据

逐条复核争议最大的边，尤其是激活与抑制、表型共现与直接调控、跨区室与反馈。比较图中边的实际起终点、标记、图例和原始页行。实体别名仅在材料明确时合并，未测过程用证据限度说明。没有支持的分子、量值或机制不得进入图。

打开 `/app/output/result.json` 与 `verification.json`，对照原始 `output_contract`。修复有明确依据的问题后重跑，再检查修改处和未授权范围。脚本回读仅证明所列的机械检查，科学正确性和最终视觉可读性仍须按实际材料检查。保留可核对来源、编辑记录和不确定项。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py review --plan /app/work/plan.json --apply
```

完整参数见 `REFERENCE.md`。小例子见 `examples/` 下的 source-plan.json、SOURCE-EXAMPLE.md 与 STYLED-LABEL.md，只用来了解接口。
