# 两类线路与双目标预制

`quantum_preproduction.py` 在独立 `E07_preproduction_package` 中生成1,000份逻辑线路、2,000份目标线路和400个每批五线路的原子批清单。硬件目标精确标识为 `tianyan176` 与 `tianyan-287`。本模块的输入为已经落盘的结果与设备观察，执行阶段为本地预制。

## 逻辑来源

- 500份局部量子消息线路复用 E02 的选定冻结前端。按 E02 的最终训练／终测键重建同一训练缩放器，从终测输入按日期资产顺序等距取样；实际特征值、资产日期、前端参数和来源SHA逐条登记。这里保留独立五期风险机制的结构迁移身份。
- 500份组合 QAOA 线路按冻结任务顺序读取 E05 的405份固定参数线路，再从 E06 评价任务按ID顺序补齐。取用规则仅检查完成身份与线路字节，对完全相同的QCIS使用SHA去重。终测质量值不参与线路选择。

字节去重后不足500份的家族产生明确覆盖错误。每个逻辑记录包含可重建数值QCIS、原始UTF-8线路SHA和父工件SHA。

## 设备快照与映射

`bind` 读取真实设备观察中的JSON配置或有界压缩JSON。配置的 `computerId` 必须等于目标，停用量子位和耦合器参与活动图筛选。按物理编号确定性遍历活动连通分量，选择六节点子图，并显式建立其物理编号与局部0—5的双射。该规则以拓扑为条件；噪声优化采用独立QAS选择规则。

每份目标线路使用真实 cqlib 1.3.11 `transpile_qcis` 在冻结六节点活动子图内完成路由。编译器末态映射通过真实SWAP网络恢复至固定物理测量顺序，随后用 SDK 检验编译前后完整64态概率。最大允许总变差为10⁻⁸。实际二量子位边必须属于冻结子图；目标线路记录最终物理位序、映射、恢复SWAP与完整门资源。

SDK 状态位轴按 `Circuit.qubits` 的首次出现顺序，校验函数显式重排为逻辑 `q5…q0`。输出物理测量顺序与该逻辑顺序的对应关系单列。数值QCIS中各物理编号来自设备原始配置，不推测编号偏移。

## 资源分配

1,000份逻辑参考概率共享给两个目标；2,000份目标各再计算一次 SDK 概率，总计最多3,000次六量子位解析等价检验。每个目标编译任务预留30 CPU秒，合计60,000秒。输入准备4,000秒、目标绑定6,000秒、汇总2,000秒构成其余12,000秒；包总上限72,000 CPU秒。硬件shots与写请求均为0。

目标任务以独占目录认领，单个进程使用单独资源账。目标之间可由远端资源守护器分配并行槽；建议保持 `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1`。目录已经存在的任务保持原身份，恢复时核对已落盘工件及资源账。

## 命令

```bash
python quantum_preproduction.py logical --e02 results/E02_mapping_v1 --data 03_data/ready/d02/core6_model_inputs --quantum-freeze quantum_freeze.json --quantum-runs quantum_units --out logical_preproduction.json
python quantum_preproduction.py bind --logical logical_preproduction.json --config176 observations/tianyan176_config.json --config287 observations/tianyan-287_config.json --out target_freeze.json
python quantum_preproduction.py compile-unit --logical logical_preproduction.json --targets target_freeze.json --runs target_units --job-id tianyan176__message_0000
python quantum_preproduction.py summarize --logical logical_preproduction.json --targets target_freeze.json --runs target_units --out preproduction_summary.json
```

`target_freeze.jobs` 给出全部2,000个可并行单元。汇总逐条检查目标身份、QCIS与资源账SHA、等价结果和总预算，再按目标组成各200个原子批。最终状态为 `PREPRODUCTION_COMPLETE`，硬件执行状态为 `NOT_SUBMITTED`。

实际设备恢复后的新冻结条件为：目标可用性及校准快照、实时线路规则和测量头核验、零费用证据、提交授权与完整预算、每原子批15秒内资源门禁及 durable intent。这些条件由后续提交包绑定，当前预制包保持其原始快照与字节。

## 定向验证

```bash
bash 05_code/env/run-in-experiment-env.sh python -B -m unittest discover -s 05_code/experiments/remote_20260908 -p 'test_quantum*.py' -v
```

测试包括JSON／压缩配置、停用拓扑与目标身份、物理编号双射、置换恢复、真实 cqlib 对局部消息和QAOA的路由等价、64态位序以及整包预算算术。
