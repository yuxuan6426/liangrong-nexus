# E05/E06 六资产量子机制执行器

`quantum_search.py` 提供冻结、独立单元执行、开发选择和成组汇总。理想演化及理想测量由本地 cqlib 1.3.11 的 `StatevectorSimulator` 执行。含噪演化调用已版本化的 `05_code/simulation/local_noise.py` 密度矩阵实现，结果分别记录后端身份。全部接口为本地计算。

## 冻结数据与目标

输入为 `03_data/ready/d02/execution/holding_daily.parquet` 中六资产固定合约记录。每个信号日的五个持有日收益直接复合，形成次日开盘至第五日收盘的实际五期收益。各基例只使用已完成持有的最近126个完整六资产窗口，均值和 LedoitWolf 协方差由这些收益估计。窗口可以重叠，估计对象为该历史机制的五期分布。九个基例日期在2019—2021年覆盖合格的日期中按序号等距确定。

E05 固定 K=3、交易成本0.001、前持仓为前三资产各1/3。九基例与风险系数0.1、1、10组成27个目标。`xᵀQx+constant` 在全部64个二元状态上核对原组合目标。QAOA 以 `|111000⟩` 对应的 Q0—Q2 占据状态初始化；每个混合边实现 `exp[-iβ(XX+YY)/2]`，固定基数概率守恒。三深度、五种子各执行至多100次理想解析优化，再固定参数完成256/1024/4096 shots。主要终点预定为深度3、4096 shots、种子均值；其余配置保留在逐单元结果。27个目标的配对推断同时给出九基础日期成簇的敏感性区间。

E06 在风险系数1的首个基例和开发种子1601—1603上评价30个候选。候选由三深度与十种固定连通混合边序组成。固定模板、资源选择、噪声感知分别冻结五个候选；余八基例与新种子1701—1705形成评价域。理想、低、中、高通道均在主冻结文件中给出概率。单量子位通道为 `(1-p)ρ+pI/2`；二量子位门后对两个端点分别施加独立局部通道；读出矩阵行表示真值、列表示观测值。

含噪主要目标采用同一完整二元惩罚目标 `C0+A(Σx−K)²`，其中 `A=1.01×(Σ|Qii|+2Σi<j|Qij|)+10⁻¹²`，所有不可行状态的目标值高于可行最优值。结果同时报告可行概率、条件可行目标差、最佳可行样本差及相对理想分布的总变差。零可行样本的条件目标值为空，并由 `ZERO_FEASIBLE_COUNT` 精确标识；完整惩罚目标仍具有定义。

## 运行接口

以下 `python` 指已经安装固定依赖的实验环境。主冻结输出应放入本轮远端 campaign 根目录。每个 worker 只运行一个冻结任务，外层调度最多16槽并保持总内存24GiB。建议调用前设置 `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1`。

```bash
python quantum_search.py freeze --campaign campaign.json --out quantum_freeze.json
python quantum_search.py run-unit --freeze quantum_freeze.json --runs quantum_units --job-id e05_B01_L0.1_p1_s1701
python quantum_search.py run-unit --freeze quantum_freeze.json --runs quantum_units --job-id e06_dev_qas_00_s1601
python quantum_search.py select-e06 --freeze quantum_freeze.json --runs quantum_units --out e06_selection.json
python quantum_search.py run-unit --freeze quantum_freeze.json --runs quantum_units --job-id e06_eval_B02_fixed_r0_s1701 --selection e06_selection.json
python quantum_search.py summarize --freeze quantum_freeze.json --runs quantum_units --out e05_summary.json --experiment E05
python quantum_search.py summarize --freeze quantum_freeze.json --runs quantum_units --out e06_summary.json --experiment E06 --selection e06_selection.json
```

`freeze.jobs` 已列出全部1,095个任务，E05为405个，E06为开发90个及评价600个。E06 评价任务先冻结策略和候选序号，开发结束后由唯一选择文件解析实际候选。评价执行前校验该选择文件的父冻结SHA。相同候选出现在多策略时，各策略保留其独立任务和完整测量预算；配对种子使用共同随机数。

## 预算与恢复

E05 终测量为2,177,280 shots，均匀可行参照另计等量 `classical_draws`。405个任务各预留180 CPU秒，合计72,900秒；组预算剩余13,500秒供汇总和调度。E06 开发368,640、评价2,457,600 shots，合计2,826,240；690任务各240 CPU秒，合计165,600秒，组预算剩余7,200秒。每个任务的优化和最终演化／抽样各有事前预算，所有随机种子、参数和位序均落盘。

每个任务目录通过独占创建认领，包含 `intent.json`、资源账、固定参数线路及最终 `result.json`。存在的任务目录保持检查状态；调度器可验证已完成结果后跳过，停止的任务以新冻结身份处理。汇总要求所有预枚举结果、身份、资源账SHA和shots守恒全部满足。单份JSON限制为8MiB，密度矩阵仅在进程内使用，输出保留64态概率与计数。

## 定向验证

```bash
bash 05_code/env/run-in-experiment-env.sh python -B -m unittest discover -s 05_code/experiments/remote_20260908 -p test_quantum_search.py -v
```

测试覆盖原目标／QUBO、SDK与独立XY哈密顿量、SDK与理想密度概率、位序、固定基数、噪声概率守恒、实际五期收益时间边界、优化评价上限、零可行条件值及完整预算算术。
