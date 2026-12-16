# 远端数据回传与本地归档

本轮已通过私有 Gitee 回传项目数据，本地逐字节覆盖267,581个文件；远端已于北京时间2026-09-09 02:21完成关机确认，实例磁盘保留。云端原受理总体为1,000条线路，本地归档999条有效结果、1条平台终态回执，累计1,022,976次有效测量。

| 完成证据 | 入口 |
| --- | --- |
| 全量回传与逐字节覆盖 | [完成回执](transfer_runs/completion_receipt.json)、[覆盖清单](transfer_runs/coverage_final/coverage.json) |
| 原受理总体终态 | [终态快照](transfer_runs/terminal_snapshot_final.json) |
| 远端关机 | [关机回执](poweroff_receipt.json) |
| 本地归档与谱系 | [归档说明](local_cloud_archive_v3/README.md)、[归档索引](local_cloud_archive_v3/archive.json) |
| 当前实验正文 | [实验设计](../../../01_docs/experiment_closeout_20260908/design.md)、[实验报告](../../../01_docs/experiment_closeout_20260908/report.md) |

当前工作在本地开展已归档数据的配对统计、图表生成与正文编排。字节恢复实现见 [transfer_archive.py](transfer_archive.py)，逐文件来源由覆盖清单解析。
