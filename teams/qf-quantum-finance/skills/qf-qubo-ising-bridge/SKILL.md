---
name: qf-qubo-ising-bridge
description: 风控增强投资组合目标到对称 QUBO 矩阵与 Ising 自旋哈密顿量的严格恒等转换技能（RiskGraphToQUBOBridge）。自动输出 64 状态恒等误差上界、风险矩阵扰动敏感度界及经典穷举/贪心交换最优解。
license: Apache-2.0
---

# QF QUBO-Ising Bridge（风控组合到量子哈密顿量严格转换）

实现数学转换：
$$J(w) = -\mu^\top w + \lambda w^\top \Sigma w + c\|w - u\|_1, \quad w = x / k$$
自动构造对称 QUBO 矩阵 $Q$（含常数偏移 `offset`）与 Ising 耦合参数 $(h, J, \text{shift})$，并在全部二进制状态上逐态核验恒等误差 $< 10^{-15}$。

## 何时使用
- 需要把预期收益 $\mu$、协方差矩阵 $\Sigma$、风险厌恶系数 $\lambda$、换手成本 $c$ 与前持仓 $u$ 转换为量子退火器、相干伊辛机或门基 QAOA 可直接读取的 QUBO / Ising 参数；
- 需要验证转换前后目标值是否在浮点机器精度内逐状态严格相等，并获取经典精确最优组合作为诚实基准。

## CLI 调用方式

```bash
# 从冻结实验实例库（0..26）转换并核验第 0 号实例，可覆盖 lambda 与交易成本 cost
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-qubo-ising-bridge/scripts/bridge_tool.py   --frozen-index 0   --risk-lambda 10.0   --cost 0.001   --output D:/Q-Fintelligence/outputs/qubo_ising_bundle.json

# 或直接读取 qf-risk-graph-estimator 输出的 bridge_instance.json
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-qubo-ising-bridge/scripts/bridge_tool.py   --instance D:/Q-Fintelligence/outputs/skill_risk_demo/bridge_instance.json   --output D:/Q-Fintelligence/outputs/custom_qubo_ising.json
```
