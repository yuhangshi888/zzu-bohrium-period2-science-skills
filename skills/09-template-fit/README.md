# 学术 PPT 模板与格式适配

Migrate an existing editable deck to a real PPTX/POTX master and layout, preserve source content, reconcile geometry, and verify rendering.

Skill 入口为 SKILL.md。使用 Python 3.9+，读取平台题面和实际材料后调用 scripts 下的帮助程序。脚本产生真实可编辑源文件、实际预览和可复核证据。示例是自编的接口练习。

在 Playground 中云端安装后依 SKILL.md 执行。若在自己的环境重跑此自编示例，在本目录执行以下命令。图形导出需要 Inkscape、librsvg、CairoSVG 或 LibreOffice 等本地渲染器之一和 PDF 光栅化工具。PPTX 预览需要 LibreOffice 与 Poppler 或 pypdfium2。

    python3 examples/make_assets.py
    python3 scripts/slides.py adapt examples/plan.json --input-root examples/input --out example-result

预期结果目录含 result.json、与题目相应的可编辑文件、来源索引和预览。失败诊断见 result.json 的 uncertainties 或脚本日志。示例只展示接口和验证方式。平台成绩取决于组织方实际跑例。

## 实际渲染下的文字适配

在题目允许的范围内，为已有幻灯片适配目标母版时可设 `fit_text_to_template` 为 `true`。默认字号下限为正文 18 pt、标题 24 pt。具体任务有硬性要求时，可传入对象，例如 `{"minimum_body_pt": 20, "minimum_title_pt": 26, "slides": [2, 4]}`。采用当前 LO 渲染器，再使用 PDFium 或 Poppler 读取 PDF 的可见文字坐标。找不到唯一文字、继承样式无法调整或最小字号仍超出时会留下记录并保持原值，供人工复核。

可独立运行 `examples/TEXT-FIT.md` 的自编对照。


## 真正运行一个新案例

按 [执行入口](SKILL.md) 读题与原始材料。案例路径可通过 `--input-root` 指定，计划和中间结果用 `--work`，最终成品用 `--output`。完整参数在 [参考手册](REFERENCE.md)。机器核验报告的范围和必须人工核查的内容都写在报告中。
