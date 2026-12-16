---
name: qf-experiment-reproducer
description: 零 Token 极小资源全量实验复现与统计审计技能。一键复算量融智枢 E01–E07 共 15 项平稳区组 Bootstrap（B=2000）+ Holm 多重校正主比较、115 条样本外金融持仓路径 CVaR95，以及天衍-287 真机 1,000 条与云端 999 条配对统计。
license: Apache-2.0
---

# QF Experiment Reproducer（零 Token 全量实验复算与统计审计）

本技能在不消耗大模型推理算力、不发起任何外部网络请求的前提下，直接驱动 `D:\Q-Fintelligence\engine\qf_algorithm` 对冻结实验证据执行确定性复算并输出 Markdown 汇总表与 JSON 审计回执。

## 何时使用
- 用户要求复现项目任意一组或全部实验（`E01`–`E07`、15 项主比较、天衍-287 真机配对实验）；
- 撰写论文、答辩报告、专利交底或审稿回复时，需要精确提取经过 SHA-256 与 Holm 校正复核的效应量、95% 置信区间和 $p$ 值。

## CLI 调用方式

```bash
# 1. 复算全部 15 项注册主比较并输出 Markdown + JSON 汇总（约 3 秒）
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-experiment-reproducer/scripts/reproduce_skill.py --target statistics

# 2. 执行完整八步全链路复现门禁（E01 + E02 + 15 Holm + 115 路径 + 40 模型 + 六资产全链 + 真机1000/云999，约 10–15 秒）
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-experiment-reproducer/scripts/reproduce_skill.py --target full-audit

# 3. 单独复算 E01 数学恒等验证实验
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-experiment-reproducer/scripts/reproduce_skill.py --target E01
```
