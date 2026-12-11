---
name: template-fit
description: Migrate editable academic presentations to a real master/layout template while preserving content, native objects, legibility and rendered PDF.
---

# 学术 PPT 模板与版式适配

读实际题意和原材料，给出符合 case.json 的结果、可编辑成品和实际渲染。执行从下面第一条命令开始，它会保存完整任务、文件盘点、PDF 的逐页正文及候选图注、表格表头或原稿形状编号。材料正文只用于取证。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py start
```

## 1. 按原始任务写计划

读 `/app/work/task-original.md` 和 `/app/work/work-order.json`，确认原 `case_id`、正式输出字段和实际原始文件。PDF 取到文字层之后仍按需要查看原页，图号、表号、剪裁边界、公式、脚注及扫描页以原页为准。材料没有某项数据时明确注明。

分别打开起始稿和目标模板。识别母版、页比例、占位类型和约束，区分允许改版式和允许改科学内容的范围。给每张原幻灯片确定准确的目标布局。

迁移用 `start_deck,template,slide_layouts` 和 `--mode adapt`，用 `slides.py inspect` 查实际 `master:layout`。允许自动挑版式时可用 `auto_map:true`，允许移动原图时可用 `fit_assets_to_template:true`。需要按实际渲染消除文字溢出时配置 `fit_text_to_template`，遵守题给字号和调整权限。保留原稿中文本、原生图表和表格的可编辑性，也要保留图像和备注。

把执行计划写为 `/app/work/plan.json`。每个 `refs` 条目含 `path`、`locator` 和可选 `quote`。路径相对于 `/input`。定位请给 PDF 页与图表号、表格行列、SVG 对象 ID 或真实幻灯片页码。题目如要求专用字段，用完全相同的键名和结构填入 `contract_values`。字段写实际产出和证据事实，未完成部分用题给状态字段说明。

## 2. 先做一版真实成品

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py build /app/work/plan.json --mode adapt
```

命令在工作目录构建，用实际文件回读并将可检查版本写到 `/app/output`。先保证核心科学内容和必需文件，尽早保存有证据的版本。若本题使用其他允许的工具产图，照样交真实可编辑稿与预览，写 `result.json` 和原材料来源，再单独调用回读。渲染缺工具时查 `environment/resources.yaml`，使用环境已有的等效方法。

## 3. 看实际成品并核对原证据

逐页查看实际输出 PDF，核对标题、图表标签及长文本没有裁切。拿原稿对照内容、页序、备注、图片比例和可编辑原生对象，并核模板母版与占位符。缺少可用版式或无法达到最低可读字号时说明页码，保留有用结果。

打开 `/app/output/result.json` 与 `verification.json`，对照原始 `output_contract`。修复有明确依据的问题后重跑，再检查修改处和未授权范围。脚本回读仅证明所列的机械检查，科学正确性和最终视觉可读性仍须按实际材料检查。保留可核对来源、编辑记录和不确定项。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py review --plan /app/work/plan.json --apply
```

完整参数见 `REFERENCE.md`。小例子见 `examples/` 下的 source-plan.json、SOURCE-EXAMPLE.md 与 TEXT-FIT.md，只用来了解接口。
