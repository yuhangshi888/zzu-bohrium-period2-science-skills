# 自编细胞信号图输入示例

示例使用虚构实体和读数，用于复现可编辑图、来源回读和数值选择。

```sh
python3 scripts/case_delivery.py start --input-root examples/typed-pathway/input --work demo-work
python3 scripts/case_delivery.py build examples/typed-pathway/candidate.json --input-root examples/typed-pathway/input --work demo-work --output demo-output
```

1. 打开 `demo-output/figure.svg` 和实际 `figure.pdf`。三种同名 Reporter 分别为基因、RNA 与蛋白质。
2. 检查抑制的 T 端和激活箭头接在 Factor F 的不同位置。普通流程使用空心箭头，核质之间的转运使用虚线。
3. 图中读数 `1.20 fold` 来自 `observations.csv` 第 3 行。比较条件为实验后 30 分钟相对于对照。
4. 把同一命令的计划换成 `ambiguous.json` 或 `wrong.json`。输入选择不唯一或旧值与来源冲突时，已有可用结果保持原样。
