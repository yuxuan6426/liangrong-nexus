# 公司行动执行版本

`stock_finance_actions.py` 将已核验的 600837.SH → 601211.SH 换股事件接入实际持仓账。事件身份为 `events.json` SHA-256 `e2c0199dda1d20b1435e2a27de81e0c25dd3a33fb68524bb4be7205d2cb46672`；官方来源、文档 SHA、物理页码与日期随事件 manifest 绑定。原财务实现、冻结、路径和统计结果为独立父工件。

新数据身份为 `stock-monthly-300-corporate-actions-20260908-v2`，路径 ID 在原终测 ID 前加 `ca_v2__`。新版本完整枚举原终测 115 条路径：E04 为 4 方法 × 5 种子 × 5 成本、共 100 条；E07 为 3 方法 × 5 种子 × 1 主成本、共 15 条。共同金融日期轴和每条路径的求解任务数继承父冻结。

## 成交与股数规则

| 项目 | 冻结处理 |
| --- | --- |
| 信息可见性 | 2025-03-14 收盘可知公告；2025-03-17 新股上市开盘可用。 |
| 股数转换 | 旧 adjusted units × 股权登记日及以前最后有效旧 adj_factor × 62/100 ÷ 新股可用开盘当天 adj_factor。 |
| 既有目标持仓 | 新增与已有 601211 adjusted units 相加，记录两项各自数值和合并后总数。 |
| pending | 原证券待退出标记映射到合并证券，采用最早标记。该政策作用于合并后的整笔 601211 持仓，包含此前持有的目标证券。 |
| 信号目标 | 在公告已可见、换股尚未可用时，若实际持有的源证券已 pending，则在看次日开盘前排除目标证券。已知退市源证券同时退出新入场候选。 |
| 成交门 | 上市可用日先转股，再执行原始开盘量价/限价门与净额交易。待退出目标受阻时继续占一个 K 槽，继承待退出日期。 |
| 费用与估值 | 转股现金不变、手续费为 0。原股份沿用价与新证券当日估值之间的市值差额记录为换股重估值，进入相应持有期收益。实际开盘净额交易按原成本率计费。 |

上市可用日前沿用父版本的最后已观测开/收盘价代理。记录日换算参数只取记录日及以前的有限正 adj_factor；新股因子只在执行其上市开盘事件时读取。当前范围采用无限售普通 A 股、全部换股选择以及连续分数股研究头寸。

每个转换记录包含源/目标证券、原/新股份数、因子取值和日期、转换前后 adjusted units、原/新 mark 来源、合并情况、pending 时间、现金、费用和重估值。来源证券未持有时记录 `SOURCE_POSITION_ABSENT`。

## 父工件与预算

原 2023 开发期完全早于 2025 事件信息时点，新版本按 SHA 继承开发期 λ 与区组长度；原预测分区和风险头的 manifest/实体 SHA 在运行时复核。新版本只计算金融执行路径和原冻结统计端点，新增量子演化及 shots 均为 0。

冻结时读取原 `finance_v1/freeze.json` 与已登记 supervisor。旧路径已终态时按 supervisor 含导入 CPU 与内部 CPU 的较大值计入；进行中和原计划尚未执行的路径保留其原 CPU cap。旧风险头、分区、选择与统计同样按已用或原上限计入。预测分区准备费用归入 E04；E07 复用该共享工件。已登记开发期功效诊断也计入对应组。

每条 v2 路径为每个信号求解预留 1 CPU 秒，另预留 30 CPU 秒用于装载、持仓执行和输出。新统计预留 E04 8,000、E07 10,000 CPU 秒；新准备在两组各保守预留 500 CPU 秒。合计以各组 172,800 CPU 秒为上限，超额在创建新冻结工件之前返回 `BUDGET_INFEASIBLE`。固定 4 轮局部交换和求解器目标沿用父版本；新 CPU 门限属于修订执行资源条件，逐日求解记录继续显示实际 CPU 和迭代次数。

冻结产生独立 `preparation_budget` 和回执。父结果、原失败状态及未执行预留保持原身份；新预算记录绑定实际读取的 supervisor/ledger SHA。新旧总资源的最终复核应同时查看各运行 supervisor 与内部账。

## 运行入口

在远端已冻结实现快照中执行，下列 `R` 表示当前 campaign 根目录。每个 `run-path` 由受治理 supervisor 使用冻结的 `cpu_seconds_cap` 与 `memory_mib_cap` 调度。

```bash
python -B stock_finance_actions.py freeze \
  --stock-root "$R/stock_v1" \
  --data "$R/derived/stock_v1" \
  --legacy-root "$R/finance_v1" \
  --events "$R/derived/corporate_actions_v2/events.json" \
  --supervisors "$R/jobs" \
  --output "$R/finance_actions_v2"

python -B stock_finance_actions.py run-path \
  --stock-root "$R/stock_v1" \
  --data "$R/derived/stock_v1" \
  --finance-root "$R/finance_actions_v2" \
  --job-id '<freeze.jobs 中的 ca_v2__ ID>'
```

全部路径完成后复用冻结 `stock_report.py`：

```bash
python -B stock_report.py report-finance --finance-root "$R/finance_actions_v2" --group E04
python -B stock_report.py report-finance --finance-root "$R/finance_actions_v2" --group E07
```

新 selection 文件保留原开发源引用，并增加父 selection SHA 和换股派生关系；结果 `finance_freeze_sha256`、`data_epoch`、`run_id` 和事件 SHA 对应新执行版本。配对统计仍使用每种子端点后取均值、2000 次平稳区组 bootstrap、金融 CVaR95、Holm 主要族及相邻区组/成本敏感性。

## 定向验证

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 \
  bash 05_code/env/run-in-experiment-env.sh python -B -m unittest discover \
  -s 05_code/experiments/remote_20260908 -p test_stock_finance_actions.py -v
```

测试使用合成数组和临时父工件，核对记录日股数换算、既有持仓合并、最早 pending、开盘量价受阻、公告前后因果边界、03-17 转换日期、现金/费用/权重/复利守恒、事件前数值复现、115 路径完整冻结与超预算前置拒绝。真实市场路径由执行负责人按新冻结调度。
