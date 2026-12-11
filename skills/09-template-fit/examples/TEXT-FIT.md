# 自编窄版式对照

在第 9 题目录下运行。需要可用的 LibreOffice 和 PDFium 或 Poppler。

    python3 examples/make_text_fit_case.py fit-demo
    python3 scripts/studio.py run fit-demo/baseline.json --input-root fit-demo/input --compiled fit-demo/base.json --output fit-demo/baseline
    python3 scripts/studio.py run fit-demo/candidate.json --input-root fit-demo/input --compiled fit-demo/trial.json --output fit-demo/candidate
    python3 scripts/studio.py run fit-demo/fixed-font.json --input-root fit-demo/input --compiled fit-demo/limit.json --output fit-demo/fixed-font

逐份打开 `presentation.pdf`，比较正文和目标母版占位框。候选版的 `deck-audit.json` 会报告实际文字边界。强制保留原字号的版本应记录一次未通过后撤回的试改。样例材料由脚本生成，供复现使用。
