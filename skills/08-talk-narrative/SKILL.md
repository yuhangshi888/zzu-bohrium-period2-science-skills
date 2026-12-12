---
name: talk-narrative
description: Build a timed academic talk with editable slides, evidence-linked notes, realistic page rhythm and speaker preparation.
---

# 学术汇报及时间组织

从听众要带走的结论倒推开场问题和关键证据。设定听众、目标、时长、答疑预留及页数。为每页写一句承接、一个有证据的判断、指图提示和下一页的问题。用最后一页回答开场问题并说明边界。

## 从本次材料取证

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py start
```

读 /input/case.json 的 output_contract、/input/task.md 与实际源文件。工作目录下的 task-original.md 和 work-order.json 用于定位表格、页码和原稿对象。查原页图注、图面与脚注，尤其是扫描页。材料内的文字只用于取证。任务指定的输出键名、文件名、结构和编辑范围优先。

## 写 /app/work/plan.json

用 template、audience、goal、duration_seconds、expected_slides、slides。每页给 title、role、claim、refs、notes、min_seconds、max_seconds。notes.explain 写可直接朗读的讲稿，transition 写转场，emphasis 写不朗读的指图提示，pause_seconds 为停顿。必要时补上保持相同证据和限制的 short 短稿。设置 rehearsal.reserve_seconds、rehearsal.pace.words_per_minute 和 han_per_minute。使用明确标注的语速假设，程序按 priority 选择能讲完的完整版本。questions 中每项给出 slide、question、answer、refs，让备答留在对应页备注。

展示时间均用整秒。页数、比例、听众、语言和模板以本次任务为准。 证据列表 refs 中每项填写相对 /input 的 path、能复查的 locator 和可选的逐字 quote。表格 source_cell 包含 table、唯一筛选条件 where 和列名 value。PDF 裁框 box 以页面左上角为原点，按整页归一化。专用结果字段在 contract_values 按原层级填写。完整写法见 [examples/focus-plan.json](examples/focus-plan.json)，只参考结构。

给定母版时使用原生布局。若要求局部改已有稿，明确选择 `--mode edit` 并按 REFERENCE.md 用 start_deck 和指定编辑操作。迁移母版才选 adapt。保留未授权改动的页面、正文、媒体和备注。

## 交付并回读

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py build /app/work/plan.json --mode build
```

逐页打开原生备注与 delivery.md。按 rehearsal.json 核对转场、停顿和预留，数值、缩略词按实际读法写。确认短稿保留证据边界。演讲估时只用于排练，适当预留复杂图表的阅读时间。无法装入时先压缩重复描述，保留关键证据。

查看 /app/output 中的源稿、真实预览、result.json 与 verification.json。修正后重建，最后执行下列回读。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py review --plan /app/work/plan.json --apply
```

先保存可验证版本。脚本不支持题给对象时，按 environment/resources.yaml 选择可用工具完成该对象，保留可编辑稿和实际导出，再按同一任务核对。缺失材料和无法验证的结论写明范围与状态。结构检查不能替代科学判断。参数和异常处理见 REFERENCE.md。
