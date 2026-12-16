# 天衍287同线路参考补充实验

运行身份：hardware_matched_reference_20260908_v1。范围为既有287真实测量的1,000条实际编译线路（消息、QAOA各500条）。输入、噪声、种子和分析身份分别在计算前冻结；本汇总页在结果形成后编写。

## 当前状态

- 本地参考：1,000条理想态复算、1,000条精确含噪密度矩阵和1,024,000次有限shots抽样已完成。
- 与真机配对：1,000条、1,024,000硬件shots全覆盖，独立复核通过。
- 云端参考：7条门语义控制全部完成并通过；生产身份v2的1,000个原Query ID已全部终态：999条有效结果、1条明确平台失败、0条待定，有效shots为1,022,976。全部原始结果及回执已经Gitee回传，关机后在本地完成[谱系归档](../remote_retirement_20260909/local_cloud_archive_v3/README.md)；[999条有效线路配对统计](../../../01_docs/experiment_closeout_20260908/supporting/completion_20260909/cloud_analysis/README.md)及独立数值复核已完成。
- 文档：[总实验设计](../../../01_docs/experiment_closeout_20260908/design.md)、[实验报告](../../../01_docs/experiment_closeout_20260908/report.md)已形成当前证据版本。

## 证据入口

| 内容 | 入口 |
|---|---|
| 对照、终点、区间、停止规则 | [分析计划](analysis_plan.json) |
| 实际线路来源与冻结噪声 | [本地参考清单](local_reference/manifest.json) |
| 全量本地结果与SHA | [本地汇总](local_reference/summary.json) |
| 远端计算拉回与字节一致性 | [拉回清单](local_retrieval_manifest.json) |
| 真机与本地分布、资源、条件区间 | [分析JSON](hardware_local_comparison/analysis.json)、[逐线路CSV](hardware_local_comparison/per_circuit.csv) |
| 独立复算 | [硬件本地复核](../../../01_docs/experiment_closeout_20260908/supporting/hardware_local_review.json) |
| 原分析与绘图实现 | [实现快照](implementation_snapshots/manifest.json) |
| 云生产预算与门禁 | [v2冻结预算](cloud/production_v2/production_budget_freeze.json)、[v2分片清单](cloud/production_v2/production_manifest.json) |

全部真实测量对应同一个校准快照；提交批次自助区间描述该固定总体下的分布特征。概率向量轴为 q5…q0，测量字符串为 q0…q5，转换在逐线路分析和独立复核中完成。

## 本地复现

原始结果、计数轴序、冻结噪声和输入均已在本项目保存。使用[复现说明](../../../01_docs/experiment_closeout_20260908/reproduction.md)中的本地命令核验SHA、复算分布及生成图表。

七条门语义控制完成7,168次测量，最大TV为0.028711，满足冻结阈值0.06；[终态独立复核](recompilation_v3/terminal_review.json)记录逐条结果。
