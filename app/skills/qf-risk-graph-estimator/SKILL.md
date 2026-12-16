---
name: qf-risk-graph-estimator
description: 有向风险溢出图（VAR-FEVD）构建、协方差风险矩阵估计（因子/Ledoit-Wolf 收缩/量子残差风险）与 6-qubit 局部量子特征编码技能。适用于多资产风险传染网络建模与下行风险/收益预测。
license: Apache-2.0
---

# QF Risk Graph Estimator（有向风险溢出图与混合量子特征建模）

本技能封装了量融智枢核心风险感知前端：126 期岭正则 `VAR(1)` + 5 期广义预测误差方差分解（`FEVD`）有向风险图、`map_00` 六比特量子态演化读出（6 单比特 Z + 5 邻接 ZZ 期望），以及三类风险协方差矩阵估计（`factor` / `shrinkage` / `quantum_specific`）。

## 何时使用
- 需要分析 6 只资产之间的风险溢出方向、入边权重与图聚合特征；
- 需要比较经典因子协方差、Ledoit-Wolf 收缩协方差与量子读出特定残差风险矩阵的谱性质（最小特征值、条件数）；
- 需要为下游 `qf-qubo-ising-bridge` 生成带 SHA 谱系的收益向量 $\mu$ 与风险矩阵 $\Sigma$。

## CLI 调用方式

```bash
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-risk-graph-estimator/scripts/risk_graph_tool.py   --frozen   --risk-mode quantum_specific   --epochs 20   --output-dir D:/Q-Fintelligence/outputs/skill_risk_demo
```

可选参数：
- `--input <panel.json>`：指定自定义 `qf.normalized-panel.v2` 面板（省略且不加 `--frozen` 时使用确定性合成面板）；
- `--risk-mode {factor,shrinkage,quantum_specific}`：切换协方差估计器；
- `--epochs <int>`：图学习头训练轮数（默认 `20`）。

## 主要产物
在 `--output-dir` 下生成 `risk_artifact.json`、`bridge_instance.json`（可直接喂给 `qf-qubo-ising-bridge`）、`predictions.csv` 及 `feature_trace.npz`。
