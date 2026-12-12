# 学术汇报内容组织

Prepare an audience-specific academic talk with timed claim-led slides, evidence-bound notes, a real editable deck and anchored questions.

Skill 入口为 SKILL.md。使用 Python 3.9+，读取平台题面和实际材料后调用 scripts 下的帮助程序。脚本产生真实可编辑源文件、实际预览和可复核证据。示例是自编的接口练习。

在 Playground 中云端安装后依 SKILL.md 执行。若在自己的环境重跑此自编示例，在本目录执行以下命令。图形导出需要 Inkscape、librsvg、CairoSVG 或 LibreOffice 等本地渲染器之一和 PDF 光栅化工具。PPTX 预览需要 LibreOffice 与 Poppler 或 pypdfium2。

    python3 examples/make_assets.py
    python3 scripts/slides.py build examples/plan.json --input-root examples/input --out example-result

预期结果目录含 result.json、与题目相应的可编辑文件、来源索引和预览。失败诊断见 result.json 的 uncertainties 或脚本日志。示例只展示接口和验证方式。平台成绩取决于组织方实际跑例。


## 真正运行一个新案例

按 [执行入口](SKILL.md) 读题与原始材料。案例路径可通过 `--input-root` 指定，计划和中间结果用 `--work`，最终成品用 `--output`。完整参数在 [参考手册](REFERENCE.md)。机器核验报告的范围和必须人工核查的内容都写在报告中。

## 本版示例与复核

在可写的示例副本内运行下列命令。依赖见 requirements.txt。示例附件生成需要 reportlab 或 python-pptx，全程使用自编材料。

```sh
python3 examples/make_assets.py
python3 scripts/case_delivery.py start --input-root examples/input --work example-work
python3 scripts/case_delivery.py build examples/focus-plan.json --input-root examples/input --work example-work --output example-output --mode build
```

示例输出见 example-output 内的 result.json 和 presentation.pptx，同目录有真实预览与来源索引。三分钟自编汇报的开场长稿超过 25 秒上限，选用保留限制条件的短稿。三页分配 19、45、84 秒，预留 32 秒。删除备用短稿会拒绝超时方案。最后一页原生备注包含注明出处的备答。
