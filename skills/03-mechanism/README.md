# 生物机制图与通路图

Construct a source-evidenced editable biological pathway and distinguish gene versus protein, compartment, association, activation, inhibition, and transport.

Skill 入口为 SKILL.md。使用 Python 3.9+，读取平台题面和实际材料后调用 scripts 下的帮助程序。脚本产生真实可编辑源文件、实际预览和可复核证据。示例是自编的接口练习。

在 Playground 中云端安装后依 SKILL.md 执行。若在自己的环境重跑此自编示例，在本目录执行以下命令。图形导出需要 Inkscape、librsvg、CairoSVG 或 LibreOffice 等本地渲染器之一和 PDF 光栅化工具。PPTX 预览需要 LibreOffice 与 Poppler 或 pypdfium2。

    python3 scripts/draw.py examples/plan.json --input-root examples/input --out example-result --mode pathway

预期结果目录含 result.json、与题目相应的可编辑文件、来源索引和预览。失败诊断见 result.json 的 uncertainties 或脚本日志。示例只展示接口和验证方式。平台成绩取决于组织方实际跑例。

已有可编辑 SVG 时，可只更正一个跨 `tspan` 的标签片段。示例 `examples/STYLED-LABEL.md` 从同一份原图保留元素编号、样式、连接与其余文字，并复核真实导出。


## 真正运行一个新案例

按 [执行入口](SKILL.md) 读题与原始材料。案例路径可通过 `--input-root` 指定，计划和中间结果用 `--work`，最终成品用 `--output`。完整参数在 [参考手册](REFERENCE.md)。机器核验报告的范围和必须人工核查的内容都写在报告中。

## 本版示例与复核

在可写的示例副本内运行下列命令。依赖见 requirements.txt。示例附件生成需要 reportlab 或 python-pptx，全程使用自编材料。

```sh
python3 scripts/case_delivery.py start --input-root examples/typed-pathway/input --work example-work
python3 scripts/case_delivery.py build examples/typed-pathway/candidate.json --input-root examples/typed-pathway/input --work example-work --output example-output
```

示例输出见 example-output 内的 result.json 和 figure.svg，同目录有真实预览与来源索引。相同的自编通路有 12 个实体、11 条关系。示意图宽度从 2661 缩至 2003 个 SVG 单位，分别编码同名基因、转录本和蛋白。30 分钟的实际单元格给出 1.20 倍。错误的预期值和匹配多行的选择均被拒绝。
