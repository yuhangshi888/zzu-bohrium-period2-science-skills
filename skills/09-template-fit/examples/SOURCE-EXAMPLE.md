# 从自编来源到可编辑成品

进入这一题的 Skill 目录。这里的材料是虚构练习，允许独立运行。
依赖见 requirements.txt，生成假论文 PDF 的步骤需要 reportlab。

    python3 examples/make_source_assets.py
    python3 scripts/studio.py run examples/source-plan.json --input-root examples/input --compiled example-out/compiled-plan.json --output example-out

图题检查 SVG 及导出件。演示题检查 PPTX、逐页 PDF 和预览。也可通过 result.json 查看完成状态、来源和实际文件路径。
