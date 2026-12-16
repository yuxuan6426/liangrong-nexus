# 处理后数据与完整重建入口

本次交付将股票清洗表、冻结特征面板、模型状态及其来源索引纳入本地和私有Git。文件按原活动相对树保存在本轮`remote_results/`，重型原始下载`data/raw/`保存在远端。模型重算从已冻结月度面板开始，原始响应到清洗表的父实体审计由远端原始数据支持。

[完整覆盖清单](coverage_manifest.json)登记22,811份文件、3,686,081,663字节；其中20,666份在本次补齐前已位于本地且SHA核验通过。本次增量为2,145份文件、581,096,377字节，包括2,006份清洗表、133份月度面板、5份冻结输入和1份图构建进度记录。[归档清单](archive_manifest.json)绑定增量的逐片SHA、完整包SHA和原选择清单；[重建依赖验收](reconstruction_validation.json)记录恢复后的全量字节、数据轴及父SHA检查。

## 重建依赖

| 实验或阶段 | 已冻结输入与状态 |
| --- | --- |
| E01数学接口 | `inputs/E01_math_v1.job.json`、原实现与种子2026090801；60个合成合同案例按相同生成规则重建。 |
| E02特征映射 | 项目根`03_data/ready/d02/core6_model_inputs/`下的`features.parquet`、`labels.parquet`、`splits.csv`与`protocol.json`；`results/E02_mapping_v1/`保存划分键、候选选择、归一化参数、状态缓存及预测。 |
| 股票E03、E04、E07 | `derived/stock_v1/manifest.json`、`coverage.json`与133份`panels/*.npz`；`stock_v1/`保存冻结折划分、图、风险矩阵、量子读出、缓存归一化、头选择和35份预测模型。 |
| 风险头与金融路径 | `finance_v1/`保存5份风险模型、收益预测分区、开发选择、原路径和统计结果；均值模型含训练归一化与输出尺度，风险模型含系数、截距、输入尺度和目标尺度。 |
| 公司行动修正版 | `derived/corporate_actions_v2/events.json`、`finance_actions_v2/`及其绑定的`finance_v1/`选择、风险头和预测分区；换股事件、原始开发选择与115条测试路径保持同一谱系。 |
| E05、E06及线路迁移 | 项目根`03_data/ready/d02/execution/holding_daily.parquet`与`03_data/ready/d02/execution_protocol.json`，以及本轮`quantum_freeze.json`、优化线路、噪声配置、目标映射与预制包。 |
| 数据来源与运行身份 | `data/clean/`、`data/market_index.json`、`universe_index.json`、`universe_coverage.json`、`acquisition_state.json`与`inputs/`；来源提交、数据时期、日历和资产轴由各自manifest绑定。 |

月度面板包含日期、627只联合资产轴、前月可见成分掩码、特征与标签有效掩码，以及价格、复权因子、成交量和涨跌停字段。训练、开发与测试采用原冻结划分；模型状态和归一化参数按原训练身份复用。原始清洗程序`derive_stock.checked_table`会校验原始响应父文件，因此从原始下载重新派生面板时使用远端保留的`data/raw/`。

## 恢复与验证

按私有交付清单完整恢复Git bundle后，工作树包含上述处理后文件。独立增量归档位于私有交付仓库`processed_data/processed_rebuild_20260908_v1/archive/`，其`manifest.json`记录最多8 MiB的分片。分片恢复工具冻结于提交`6a52a3f2a2d976fdc0f2c87884fcded0cca9e4f9`。

增量归档已通过私有Git提交`d1808a9f7e76d409e78c72d2171ad4a9075721ba`交付，压缩后161,480,514字节，共20片，每片最多8 MiB。归档manifest SHA为`4028f74b8706d57b5c7ed2b3b5eab58c6fc0bbb5ee2d59da917a570e0fa8922c`，完整压缩包SHA为`bd8e0a5db78d8346d2df601ac31f0cdac4be20d30b7461a08a68f779829055c9`。本地恢复及完整依赖验收由上述验证记录定位。

在项目根执行以下命令，将`/path/to/private-delivery`替换为私有交付仓库所在目录。第一条只读核验分片、完整包、全部成员及目标目录已有文件；第二条按相同清单恢复增量。已有同SHA文件保持原字节，异字节文件由预检报告具体冲突路径。

```bash
python -B 05_code/experiments/remote_20260908/processed_rebuild_archive_v1.py restore \
  --archive /path/to/private-delivery/processed_data/processed_rebuild_20260908_v1/archive \
  --destination 04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results \
  --verify

python -B 05_code/experiments/remote_20260908/processed_rebuild_archive_v1.py restore \
  --archive /path/to/private-delivery/processed_data/processed_rebuild_20260908_v1/archive \
  --destination 04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results
```

使用已配置的实验环境核验完整依赖：

```bash
bash 05_code/env/run-in-experiment-env.sh python -B \
  05_code/experiments/remote_20260908/verify_processed_inputs_v1.py \
  --campaign-root 04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results \
  --coverage 04_experiments/runs/e01_e07_remote_20260907T160709Z/processed_rebuild/coverage_manifest.json \
  --workspace .
```

验收先逐份检查覆盖清单的字节数和SHA，再由实际面板加载函数核对日期、资产、字段及掩码，连接股票冻结、预测分区、风险头和公司行动父SHA。E02及E05/E06的既有D02输入从项目根定位，并与原冻结来源SHA核对。

公司行动v2冻结文件中的来源路径保留原远端根`/home/admin/.local/share/qf-remote-experiments/campaigns/e01_e07_remote_20260907T160709Z`。便携验收将该根映射至本地`remote_results/`后核对字节；实际重算另建复现实例，以新运行身份登记路径映射、父SHA、参数和结果。原冻结manifest、选择、模型及历史结果保持原字节。

[本轮结果](../README.md)、[执行记录](../work_record.md)及[硬件结果与176监控](../hardware_recovery.md)分别提供科学结论、历史执行和当前远端职责。
