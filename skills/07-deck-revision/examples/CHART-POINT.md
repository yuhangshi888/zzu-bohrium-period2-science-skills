# 自编原生图表单点更正

在第 7 题目录中执行。示例生成器需要 `openpyxl`，并使用自编数据。

    python3 examples/make_chart_point_case.py point-demo
    python3 scripts/studio.py run point-demo/point.json --input-root point-demo/input --compiled point-demo/change.json --output point-demo/result
    python3 scripts/studio.py run point-demo/bulk.json --input-root point-demo/input --compiled point-demo/bulk-plan.json --output point-demo/bulk

在两个演示稿里打开原生图表的编辑数据。数字都应为 9.75。单点更正保留了内嵌工作簿的 D1 归档说明和 B3 小数位设置。检查 `result.json` 可定位到数据来源的第 2 行和 `corrected_mm` 列。用 `wrong-expected.json` 可验证旧值不一致会停止。
