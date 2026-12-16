---
name: qf-hardware-receipt-auditor
description: 量子真机与云模拟器回执取证审计技能。核验测量比特位序（q0 最低有效位映射）、shots 守恒、校准快照 SHA 绑定，配对计算 TV 总变差距离、Hellinger 距离与 K-hot 可行率，支持天衍-287 归档 1,000 条线路及自定义测量计数回执审计。
license: Apache-2.0
---

# QF Hardware Receipt Auditor（量子硬件与云端回执取证审计）

针对超导量子计算机（如天衍-176 / 天衍-287）与云含噪模拟器的原始测量计数，执行严格的科学取证校验：
1. **Shots 守恒与比特串合法性**：核对所有二进制键长度、非负整数计数及 $\sum \text{counts} == \text{shots}$；
2. **位序对齐**：将左起 `q0...q5` 测量字符串翻转为 `q0` 作为最低有效位（LSB）的 64 维概率向量，消除端序错位导致的虚假高误差；
3. **五维配对距离**：计算真机 / 云含噪 / 理想态向量 / 有限抽样 / 本地显式密度矩阵噪声之间的 `TV`、$H^2$ 与 $K=3$ 基数保持率。

## CLI 调用方式

```bash
# 1. 审计已归档的天衍-287 真机 1,000 条与云端 999 条配对数据集（可按 family 过滤）
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-hardware-receipt-auditor/scripts/receipt_auditor.py archived --family all

# 2. 查询单条归档真机线路（如 qaoa_0001 或 message_0001）的完整配对指标与 Query ID
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-hardware-receipt-auditor/scripts/receipt_auditor.py inspect-circuit --circuit-id qaoa_0000

# 3. 审计自定义测量计数 JSON 文件与理想概率向量的距离与可行率
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-hardware-receipt-auditor/scripts/receipt_auditor.py custom --receipt <counts.json>
```
