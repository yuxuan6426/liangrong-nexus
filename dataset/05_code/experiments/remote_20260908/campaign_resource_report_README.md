# Campaign 资源汇总

`campaign_resource_report.py` 使用 Python 标准库，从指定 campaign 的元数据形成独立 JSON 快照。源目录保持只读，结果写入显式指定的新路径。每条输入保留相对路径、SHA-256 和字节数；终态、运行身份和实现 SHA 来自原始记录。

## 运行

```bash
python3 -B 05_code/experiments/remote_20260908/campaign_resource_report.py \
  --root /home/admin/.local/share/qf-remote-experiments/campaigns/e01_e07_remote_20260907T160709Z \
  --output /home/admin/.local/share/qf-remote-experiments/campaigns/e01_e07_remote_20260907T160709Z/reports/resource_snapshot_20260908.json
```

本地镜像维持 campaign 内相对布局，使用 `--source-root` 解析记录中的原远端绝对路径：

```bash
python3 -B 05_code/experiments/remote_20260908/campaign_resource_report.py \
  --root 04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results \
  --source-root /home/admin/.local/share/qf-remote-experiments/campaigns/e01_e07_remote_20260907T160709Z \
  --output 90_checks/remote_20260908/resource_snapshot_20260908.json
```

输出路径必须尚未存在，文件名应表示独立报告。CLI 标准输出仅含报告路径、SHA、字节数和状态，完整条目写入 JSON 文件。工具导入不会读取数据或生成文件。正式 campaign 汇总由本轮执行负责人触发。

## 计量口径

| 口径 | 来源 | 聚合规则 |
| --- | --- | --- |
| 含导入 CPU | `jobs/*/state.json` 的 `cpu_seconds` | 每个 supervisor job 累加一次。包含受监督 Python 进程导入及子进程 CPU；supervisor 自身解释器 CPU 属外层调度开销。 |
| 模块内部 CPU | `resource_ledger.json.used.cpu_seconds`；图构建/头选择/预测的顶层 CPU 字段 | 每份源账一次。图 manifest 已合计工作进程，内部 `records` 保持引用；父 summary 的资源合计保持引用。 |
| 内存 | `peak_observed_rss_bytes`、`memory_mib` | 分组取最大值并保留逐 job 值。前者是采样得到的进程树 RSS，后者是声明的地址空间上限及内存预留；跨任务最大值的时间条件保持原记录范围。 |
| SDK/解析演化 | ledger 的原字段名 | 分别保留 `analytic_calls`、`analytic_evolutions`、`density_evolutions`、`sdk_calls`；原字段来源可逐项定位。 |
| 本地 shots | ledger 的 `shots` | 依据原实验身份解释为有限采样或含噪模拟计数，云端结果另列。`classical_draws` 保留独立字段。 |
| 未结束原子单元 | ledger 的 `active.*.worst` | 单列保留预算；与 `used` 的关系按原冻结合同判断。 |

两列 CPU 描述重叠的同一计算过程，报告分别展示。E04/E07 共同预处理、E05/E06 共同问题冻结进入共享组，避免未经约定的组间分摊。未识别脚本进入 `UNKNOWN`，输出原 job ID；已识别内部账若缺 supervisor 对应记录，列入 `unlinked_internal_sources`。

公司行动执行脚本 `stock_finance_actions.py` 的 `ca_v2__E04_*` / `ca_v2__E07_*` 路径分别归入对应组的 `FINANCE_ACTIONS_V2` 子项；`finance_actions_v2` 上的原统计器归入 `STATISTICS_ACTIONS_V2`。换股冻结的 supervisor 及 `preparation_budget` 内部账进入 `E04_E07_SHARED / CORPORATE_ACTION_PREPARATION`，实际 CPU 各计一次。新冻结在 E04、E07 各保守预留的 500 秒属于预算条件，测得的共享准备 CPU 保持独立来源。

预制 v1、v2 按实现脚本和输出身份分别归组。恢复冻结中的 v1 已成功目标为复用引用；失败单元的额外实际 SDK 调用通过原 ledger 和 supervisor 双 SHA 补充。原 active 预留保持可见。诊断 manifest 的保守 CPU 费用、测量片段、SDK 次数和合同测试次数分列；`preproduction_reconciliation` 给出生产用量与补充调用的对账入口。恢复冻结/汇总的 supervisor 实耗覆盖对应导入成本。

`materialize_hardware_package.py` 导出的独立 QCIS 进入 `E07 / PREPRODUCTION_MATERIALIZATION`，其 supervisor CPU 纳入预制计量。若先前导入失败与后续成功进程指向同一输出，报告保留两次 supervisor 实耗和多个路径关联事实，唯一内部 ledger 计量一次；相应问题由原 stderr 与运行时间证明具体归属。

## 云调用状态

工具读取 `*/ledger/ledger.json` 的 SDK 账，并核验冻结批次、intent、写响应、受理回执及终态结果的 SHA。查询、登录、设备读取保留 `read_requests_reserved` 原计数；读请求与实验写请求分别展示。

- 已准备批次：记录线路与 shots 预留。
- 有写响应或受理回执：形成已观察写请求下界；仅 durable intent 的情况形成可能写请求上界。`NOT_SENT_RESOURCE_EXPIRED` 维持其零写请求身份。
- 受理回执：完整字符串 Query ID 全局去重，并核对批内数量及 ledger 归属。重复 ID 进入问题清单。
- 完整结果：核对 Query ID、线路 ID、测量位顺序、二进制 counts 和 shots 守恒，按唯一 Query ID 累加终态 shots。
- `UNKNOWN_SUBMIT_OUTCOME` 和 `SUBMIT_INTENT_DURABLE`：原批全部 shots 预留保留。终态证据校验异常同样保留预算；已核验写请求仍在报告中。

`sdk_reference/parsed_existing_v2/inspection.json` 等只读纠正解析工件须绑定派生文件 SHA、原始响应 SHA、冻结批次 SHA 和请求 SHA，且声明读取网络次数为 0、原 ledger 未修改。其完整结果可计入独立终态列，原 `RESULT_INVALID` 仍保留原状态。derived inspection 的父 ledger SHA 与当前快照是否相同会单独显示。云写请求数、ID 数、终态 shots、未知/异常保留预算各自有明确定义；这些不同统计轴保持分列。

## 范围与检查

扫描固定名称的实验元数据，并剪枝行情数据、原始/清洗数据、实现快照、输入数组、采集和环境目录。工具不导入 SDK，不启动实验，不使用网络。凭据路径和符号链接不作为输入。运行中的任务保留缺失 CPU 值及 `PARTIAL_RUNNING_SNAPSHOT` 状态，最终终态后生成新快照。该报告覆盖已登记 supervisor 和内部元数据；未登记进程、采集器和独立外层调度 CPU 的核算需要对应来源记录。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover \
  -s 05_code/experiments/remote_20260908 \
  -p test_campaign_resource_report.py -v
```

定向测试只使用临时夹具，覆盖 CPU 视图、汇总去重、原运行身份、v1/v2 与失败补账、进行中任务、云状态/位序/守恒、跨包 Query ID 去重、只读纠正解析、SHA 异常保留预算、路径边界与新建输出。
