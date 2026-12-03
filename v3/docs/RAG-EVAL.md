# 检索评估（BM25 vs BM25+LSA 融合）

- 语料：8 篇 / 8 段（constructed fixture; relevance is correct by construction）
- 查询：10 条，分 verbatim 与 paraphrase 两族，k=5
- 口径限制：真实文献检索质量。构造语料没有标注噪声、长尾与领域黑话偏移，这里的数字是干净问题上的上界。

| 模式:族 | n | recall@1 | recall@3 | recall@5 | MRR |
|---|---|---|---|---|---|
| lexical:verbatim | 4 | 1.00 | 1.00 | 1.00 | 1.000 |
| lexical:paraphrase | 6 | 0.83 | 0.83 | 0.83 | 0.833 |
| lexical:all | 10 | 0.90 | 0.90 | 0.90 | 0.900 |
| hybrid:verbatim | 4 | 1.00 | 1.00 | 1.00 | 1.000 |
| hybrid:paraphrase | 6 | 0.83 | 0.83 | 0.83 | 0.833 |
| hybrid:all | 10 | 0.90 | 0.90 | 0.90 | 0.900 |

## 逐条

| 族 | 期望来源 | 查询 | lexical 名次 | hybrid 名次 |
|---|---|---|---|---|
| verbatim | egfr-resistance.txt | gatekeeper substitution kinase domain irreversible inhibitor | 1 | 1 |
| verbatim | herb-licorice.txt | glycyrrhizin hydrolysed by gut bacteria before absorption | 1 | 1 |
| verbatim | docking-basics.txt | search box must contain the pocket empirical function | 1 | 1 |
| verbatim | md-stability.txt | radius of gyration describes compactness trajectory | 1 | 1 |
| paraphrase | egfr-resistance.txt | altered protein shape from a point change blocks drug binding | 未检回 | 未检回 |
| paraphrase | herb-licorice.txt | sweet root compound causing high blood pressure and low potassium | 1 | 1 |
| paraphrase | docking-basics.txt | shape complementarity scoring places a small molecule in a cavity | 1 | 1 |
| paraphrase | batch-effect.txt | technical shift between processing runs overwhelms the biological signal | 1 | 1 |
| paraphrase | calibration.txt | predicted probability versus observed frequency agreement | 1 | 1 |
| paraphrase | screening-alerts.txt | assay interference caused by compound aggregation | 1 | 1 |

## 诊断

- top-1 完全一致：10/10
- 两族都检不回的查询：1 条
- LSA 用了 7 维、解释方差 0.876993；两族差异见上表，未做进一步推断。
- LSA 记录：backend=LSA components=7 vocabulary=305 explained_variance=0.876993

