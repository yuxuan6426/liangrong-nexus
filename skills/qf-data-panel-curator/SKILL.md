---
name: qf-data-panel-curator
description: 金融多资产收益率面板清洗、防前视泄漏（Point-in-Time）时钟校验与规范化转换技能。适用于导入股票/资产 CSV 行情、校验 t 收盘信号 / t+1 开盘入场 / t+2 开盘退出因果约束，或提取冻结沪深 300 六资产基准面板。
license: Apache-2.0
---

# QF Data Panel Curator（金融面板清洗与防泄漏校验）

本技能提供确定性的多资产收益率面板构建与严格因果时钟核验（`qf.normalized-panel.v2`），杜绝量化与量子机器学习中的未来函数泄漏。

## 何时使用
- 用户上传或指定了股票/资产日频收益率 CSV，需要转为可进入风险图与 QUBO 优化的规范化输入；
- 需要验证某个面板数据是否满足严格递增交易日、6 唯一资产轴、收益率 $> -1$、末两期未观测标签屏蔽（`label_valid[-2:] == False`）等硬性约束；
- 需要提取本项目冻结的沪深 300 六资产真实开发窗口或可复现合成面板。

## CLI 调用方式

使用工作区 Python 3.11 环境执行 `scripts/panel_tool.py`：

```bash
# 1. 导出并核验冻结真实六资产窗口（164 期无缺失交易日）
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-data-panel-curator/scripts/panel_tool.py export --mode frozen --output D:/Q-Fintelligence/outputs/frozen_panel.json

# 2. 将外部宽表 CSV（含 date 列与 6 个资产简单收益率列）转换为规范化面板
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-data-panel-curator/scripts/panel_tool.py from-csv --csv <path/to/returns.csv> --output D:/Q-Fintelligence/outputs/custom_panel.json

# 3. 校验既有面板 JSON 是否符合无前视泄漏合同
D:/Q-Fintelligence/.venv/Scripts/python.exe D:/Q-Fintelligence/skills/qf-data-panel-curator/scripts/panel_tool.py validate --input D:/Q-Fintelligence/outputs/frozen_panel.json
```

## 输出合同
脚本向标准输出打印紧凑 JSON（含 `status`、`data_epoch`、`asset_order`、`date_count`、`date_range`、`sha256`），大数组落盘至 `--output` 指定路径，避免占用对话上下文 Token。
