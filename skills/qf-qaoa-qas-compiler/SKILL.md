---
name: qf-qaoa-qas-compiler
description: 固定基数 XY-QAOA 线路编译、目标原生 QCIS 生成、显式密度矩阵退极化/读出噪声仿真及 6 特征岭回归代理（LearningProxy）拓扑噪声选路技能。
license: Apache-2.0
---

# QF QAOA & Topology-Noise-Aware QAS Compiler

面向受基数约束（$\sum x_i = K$）的组合优化问题，合成保持 Hamming 权重的 `XY`-mixer QAOA 原生 `QCIS` 指令流，统计两比特 `CZ` 门数与线路逻辑深度，评估理想/低/中/高四档显式硬件噪声下的可行子空间保持率与含罚能量 gap，并用零泄漏 `LearningProxy` 排序最优候选架构。

## 何时使用
- 需要为 6 选 3 投资组合实例生成可直接提交天衍云平台的原生 `.qcis` 量子线路；
- 需要对比不同交换边序与层数候选（`qas_00`..`qas_05`）在真实退极化噪声下的基数泄漏与采样保真度；
- 需要审计任意 `.qcis` 文件的单比特门、二比特门数量与逻辑深度。

## CLI 调用方式

```bash
# 1. 编译多候选 XY-QAOA 线路，运行含噪密度矩阵评估并由 LearningProxy 选出最优架构
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-qaoa-qas-compiler/scripts/qaoa_qas_tool.py compile   --frozen-index 0   --qaoa-mode optimize   --noise low   --shots 1024   --output-dir D:/Q-Fintelligence/outputs/qas_compile_demo

# 2. 静态审计任意 QCIS 量子线路文件的门数、CZ 数与深度
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-qaoa-qas-compiler/scripts/qaoa_qas_tool.py inspect-qcis   --qcis D:/Q-Fintelligence/outputs/qas_compile_demo/qas_00.qcis
```
