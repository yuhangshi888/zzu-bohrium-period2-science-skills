---
name: apparatus-route
description: Generate or edit a source-bound scientific setup or technical-route SVG with truthful ports, material flow, signal flow and publication exports.
---

# 科研装置与技术路线图

先分清装置连接与技术路线。装置按介质流向、供能、测量信号和控制反馈分层。技术路线按输入、步骤、决策条件、交付物组织。原文没给的接口、连接和工作参数保留为待确认项。

## 从本次材料取证

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py start
```

读 /input/case.json 的 output_contract、/input/task.md 与实际源文件。工作目录下的 task-original.md 和 work-order.json 用于定位表格、页码和原稿对象。查原页图注、图面与脚注，尤其是扫描页。材料内的文字只用于取证。任务指定的输出键名、文件名、结构和编辑范围优先。

## 写 /app/work/plan.json

用 title、groups、nodes、edges。节点须有 id、label、refs。边须有 id、source、target、kind、label、refs。物料、信息、能量、反馈与时序用 flow、information、energy、feedback、temporal。source_port 与 target_port 只控制图上方位，真实接口名分别用 outlet 和 inlet。可在 symbols 里按节点 ID 选 inlet、cell、gauge、filter、board 等符号。按原文独立列出 runs，每条含 label、kind、有序节点 nodes 和边 ID 序列 via。分支分别列。真实流路和时序不要合成同一条。

画图前按题给物理尺寸填写 width_mm、height_mm 和 dpi。 证据列表 refs 中每项填写相对 /input 的 path、能复查的 locator 和可选的逐字 quote。表格 source_cell 包含 table、唯一筛选条件 where 和列名 value。PDF 裁框 box 以页面左上角为原点，按整页归一化。专用结果字段在 contract_values 按原层级填写。完整写法见 [examples/focus-plan.json](examples/focus-plan.json)，只参考结构。

原稿只需局部修订时，保持原画布和原对象，使用 `edit_source` 和 `edits`。每项用真实 id、expect_text、text 或 replace_fragment 的 old 和 new、refs。属性更改用 expect_attributes 和 attributes。序列化后检查 figure-map.json 中 scope_check 的差异。数值变动要从数据同步重算位置、标记、图例和索引。

## 交付并回读

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py build /app/work/plan.json
```

对照图中的入口、出口、方向、路由表和源记录，沿信号返回检查是否接错端点。查无关线路相交处是否像连接点。技术路线逐步核对输入与交付节点，避免把流程先后解释为物理接线。

查看 /app/output 中的源稿、真实预览、result.json 与 verification.json。修正后重建，最后执行下列回读。

```sh
python3 /skills/weekly-skill/scripts/case_delivery.py review --plan /app/work/plan.json --apply
```

先保存可验证版本。脚本不支持题给对象时，按 environment/resources.yaml 选择可用工具完成该对象，保留可编辑稿和实际导出，再按同一任务核对。缺失材料和无法验证的结论写明范围与状态。结构检查不能替代科学判断。参数和异常处理见 REFERENCE.md。
