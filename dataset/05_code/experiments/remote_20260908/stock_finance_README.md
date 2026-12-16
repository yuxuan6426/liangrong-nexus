# 股票金融执行与配对统计

本模块把已冻结的 E03 预测接入 E04/E07 日历持仓账，并形成 E03/E04/E07 配对统计。每个股票信号在 t 收盘形成，t+1 开盘执行，t+2 开盘完成一个收益区间。股票池采用前一月成分快照；入场资格只使用信号日 `feature_valid`、至少 60 个历史开盘收益观测及待退出持仓身份。

执行采用净额调仓、分数持仓和现金账户。原始开盘价、正日成交量及严格位于上下限之间的开盘价构成成交代理。受阻仓位继续占用五个槽，未成交目标留现金；开盘成交状态只决定已选目标的实际成交。持仓以提供方调整因子定义的单位核算，交易金额及成本按原始开盘成交金额核算。目标价值为扣费后 NAV/5，锁定仓位漂移占用资金时，空闲目标等额缩减。手续费按实际净交易金额收取，连续持有同一数量的成本为零。

收益使用简单收益单位。第一次入场费用分配到首个持有区间，此后每个开盘费用分配到该开盘结束的区间。主终点包含共同终点的退出尝试；受阻仓位按该时点可见价格计值，后续退出及费用形成独立清算尾部。缺失开盘标记采用此前最近可见收盘或开盘标记；账本保存标记来源日期、受阻退出日期、现金、持仓、逐笔费用和财富路径。

E04 比较 classical μ/factor Σ、selected μ/factor Σ、selected μ/shrinkage Σ、selected μ/readout risk Σ。E07 比较 selected/full、classical、fixed，三者使用同一因子风险形式。经典参考的实际持仓进入统一系数目标的辅助比较；该量是有界求解器分数，其适用条件记录在逐日账本。

独立风险头使用已冻结 selected/directional 量子观测，在 final.train 的成熟一期收益上训练 40 epoch 经典 SGD。目标为前 126 期开盘收益均值中心化后，经信号日 Λ 投影所得的特异创新平方。加载与因子协方差保持相同，预测 d 的下限为 1e-8。五个种子各预留 2,400 CPU 秒，总计 12,000 秒；新增量子演化和 shots 均为 0。

## 执行顺序

以下命令在已有项目 Python 环境中运行。`STOCK` 指向完成 days/caches/predictions 的 `stock_v1`，`DATA` 指向远端派生面板，`FINANCE` 为新的金融运行目录。每个命令从新输出单元开始；已有路径保留其资源账与状态，恢复使用新的明确冻结身份。

```bash
python stock_finance.py freeze --stock-root "$STOCK" --data "$DATA" --campaign "$CAMPAIGN" --output "$FINANCE"
python stock_finance.py partition --stock-root "$STOCK" --finance-root "$FINANCE"
python stock_finance.py risk-head --stock-root "$STOCK" --data "$DATA" --finance-root "$FINANCE" --seed 1701
python stock_finance.py run-path --stock-root "$STOCK" --data "$DATA" --finance-root "$FINANCE" --job-id "$JOB_ID"
python stock_report.py select-finance --finance-root "$FINANCE" --group E04
python stock_report.py select-finance --finance-root "$FINANCE" --group E07
python stock_report.py report-finance --finance-root "$FINANCE" --group E04
python stock_report.py report-finance --finance-root "$FINANCE" --group E07
python stock_report.py select-prediction --finance-root "$FINANCE"
python stock_report.py report-prediction --finance-root "$FINANCE"
```

冻结先于任何金融效果计算。分区命令将生产者已有的 35 个联合预测文件按既定日期机械拆成 70 份 development/test 文件，保存源 SHA、位于同一资产轴的预测和标签；分区过程中不计算模型终点。随后运行五个风险头及 105 条开发路径。两组 `select-finance` 读取完整开发路径，分别从 λ={0.1,1,10} 按经典方法的五种子 CVaR 均值选定一个共用 λ，并固定时间区组长度。选择文件产生后才启动 115 条终测路径；终测路径绑定选择 SHA。

E04 开发 60 路径、终测 100 路径；E07 开发 45 路径、终测 15 路径。每条路径包含其全部预定日期，逐日求解器任务上限完全继承 stock freeze。每条路径独立进程、单线程 BLAS、1,024 MiB 内存单元。调度器按登记的 16 CPU/24 GiB 总资源上限分配并发。每次求解在执行前准入，记录独立求解 CPU 秒和任务数；路径整体还计量数据读取、成交账、清算尾部及输出 CPU。

E04 CPU 预算为求解器 120,000、风险头 12,000、路径附加 28,800、分区与统计 12,000 秒，总上限 172,800。E07 为求解器 60,000、路径附加 100,800、统计 12,000 秒，总上限 172,800。实际逐日求解预留与路径预留均在冻结时求和验算，开发和终测任务完整枚举。输出 JSON/NPZ 单件上限 8 MiB；原始及清洗面板留在远端，本地回传派生结果、账本与索引。

## 统计与证据

所有主终点先对每个种子的完整日历损失计算 CVaR95，再取种子算术平均。95% 区间和中心化双侧 p 值采用相同日期索引的配对 stationary bootstrap，2,000 次重采样；Holm 校正分别覆盖 E04 三项、E07 两项主比较。区组长度从 2023 经典开发代理选定，报告相邻网格长度。成本网格属于预定敏感性分析；MDD 从含初始费用的完整财富路径计算，重采样区间标记为路径敏感性。

E03 日均 MAE/MSE/RMSE 在全部方法和种子的共同可见标签掩码上计算；该未来标签掩码仅用于预测误差统计。方向图对经典、自图、反向图和随机图的 MAE 为四项主比较。E03 统计总额分配为 root 的有限 shots 包 1,000、开发区组选择 2,000、预测报告 9,000 CPU 秒。报告引用 `stock_v1/finite_shots/result.json` 的完整 SHA 链，保留 384 单元、2,064,384 shots、0 新演化及 selected 单层 CZ/Z/ZZ 的经典解析表达信息。

本模块生成 `LOCAL_VERIFIED` 的经典成交模拟与本地 SDK 冻结预测统计。每份工件绑定 campaign、data epoch、冻结输入、实现 SHA、参数与父工件，硬件调用数为 0。远端执行前运行以下定向合同测试：

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -B -m unittest discover -s 05_code/experiments/remote_20260908 -p test_stock_finance.py -v
```

测试覆盖净额费用、现金与权重守恒、锁定仓位、延期清算、信号可见性、价格标记时序、调整单位、CVaR 种子聚合，以及 freeze→预测分区→风险头→开发与终测路径的合成接口烟测。
