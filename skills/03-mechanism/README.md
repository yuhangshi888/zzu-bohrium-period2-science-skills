# 生物机制图与通路图

Construct a source-evidenced editable biological pathway and distinguish gene versus protein, compartment, association, activation, inhibition, and transport.

Skill 入口为 SKILL.md。使用 Python 3.9+，读取平台题面和实际材料后调用 scripts 下的帮助程序。脚本产生真实可编辑源文件、实际预览和可复核证据。示例是自编的接口练习。

在 Playground 中云端安装后依 SKILL.md 执行。若在自己的环境重跑此自编示例，在本目录执行以下命令。图形导出需要 Inkscape、librsvg、CairoSVG 或 LibreOffice 等本地渲染器之一和 PDF 光栅化工具。PPTX 预览需要 LibreOffice 与 Poppler 或 pypdfium2。

    python3 scripts/draw.py examples/plan.json --input-root examples/input --out example-result --mode pathway

预期结果目录含 result.json、与题目相应的可编辑文件、来源索引和预览。失败诊断见 result.json 的 uncertainties 或脚本日志。示例只展示接口和验证方式。平台成绩取决于组织方实际跑例。

已有可编辑 SVG 时，可只更正一个跨 `tspan` 的标签片段。示例 `examples/STYLED-LABEL.md` 从同一份原图保留元素编号、样式、连接与其余文字，并复核真实导出。
