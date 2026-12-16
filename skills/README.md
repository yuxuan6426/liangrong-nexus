# 量融智枢（Q-Fintelligence）开放标准 Agent Skills 矩阵

本目录下的 7 项技能全部遵循开放 **Agent Skills（`SKILL.md`）** 标准与 **OpenMausBot / BotMRR v2** 规范，每项技能均配备可在 Windows Python 3.11 下独立运行的确定性脚本（零大模型幻觉、极小上下文开销）：

| 技能目录 | 功能定位 | 主脚本入口 |
|---|---|---|
| [`qf-data-panel-curator`](./qf-data-panel-curator/SKILL.md) | 金融多资产面板清洗、CSV 导入与防前视泄漏（$t / t+1 / t+2$）校验 | `scripts/panel_tool.py` |
| [`qf-risk-graph-estimator`](./qf-risk-graph-estimator/SKILL.md) | `VAR(1)-FEVD` 有向风险溢出图、三类协方差估计与 6-qubit 量子特征编码 | `scripts/risk_graph_tool.py` |
| [`qf-qubo-ising-bridge`](./qf-qubo-ising-bridge/SKILL.md) | `RiskGraphToQUBOBridge` 对称 QUBO / Ising 严格恒等转换与经典基准求解 | `scripts/bridge_tool.py` |
| [`qf-qaoa-qas-compiler`](./qf-qaoa-qas-compiler/SKILL.md) | 固定基数 `XY-QAOA` 原生 `QCIS` 编译、密度矩阵含噪仿真与 `LearningProxy` 选路 | `scripts/qaoa_qas_tool.py` |
| [`qf-hardware-receipt-auditor`](./qf-hardware-receipt-auditor/SKILL.md) | 天衍超导真机/云端回执位序对齐、shots 守恒及五维分布距离审计 | `scripts/receipt_auditor.py` |
| [`qf-experiment-reproducer`](./qf-experiment-reproducer/SKILL.md) | 零 Token 一键复算 E01–E07 15 项 Holm 主比较与真机/云配对实验 | `scripts/reproduce_skill.py` |
| [`bocha-web-search`](./bocha-web-search/SKILL.md) | 博查实时联网搜索与规范化内联引用核查 | `scripts/bocha_search.py` |

## 跨宿主复用方式
- **在本项目桌面端（QF Bot / OpenMausBot）**：已预绑定至 `teams/qf-quantum-finance/` 四角色岗位小队，开箱即用；
- **在 Antigravity / Claude Code / Codex / OpenClaw**：直接将任一子目录复制到全局 `skills/` 目录即可自动识别发现。
