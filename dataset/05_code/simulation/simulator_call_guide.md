# 仿真机与含噪仿真机调用指南

适用工作区：`/home/yuxuan/projects/Q-Fintelligence-Algorithm-Achievement`。接口基线为 **cqlib 1.3.11 / Python 3.11**，核验日期为 **2026-09-08**。本文汇总现有本地实现、平台文档和已保存的云端回执，供后续实验复用。

## 1. 先选择执行入口

| 需求 | 入口 | 本地记录与验证范围 |
| --- | --- | --- |
| 快速理想概率、有限 shots 对照 | cqlib `StatevectorSimulator` | 38 条线路本地理想对照已通过，无需账户 |
| 本地可控含噪实验 | [local_sim_run.py](local_sim_run.py) / [local_noise.py](local_noise.py) | 2,318 组精确配置、34,770 组采样记录已验收 |
| 普通云端全振幅仿真 | `TianYanPlatform.submit_experiment(machine_name="tianyan_sw")` | 有历史结果；旧 QAS30 外调入口已封存，当前没有新的通用执行器 |
| 云端含噪仿真 | `TianYanPlatform.submit_experiment(machine_name="tianyan_swn", noise=..., rules=...)` | [修正版64条云含噪参考全部完成](../../04_experiments/runs/cloud_noise_repaired_20260908_v7/report.md)；历史单次[受控调用实现](tianyan_swn_sdk_once.py)保留 |
| 网页搭建与检查线路 | [图形化编程](https://qc.zdxlz.com/mkdocs/zh/part4/graphic_lab.html) | QCIS 与图同步；应导出 QCIS、噪声参数和测量位序供 SDK 使用 |

普通仿真机与含噪仿真机是不同的后端，账户凭据名称不决定目标设备。`TIANYAN176_CONNECTION_KEY` 对应账户已成功访问 `tianyan_swn`；提交时由 `machine_name` 选择后端。

[2026-09-06 平台观察](../../04_experiments/runs/noise_sim_reproduction_20260906T124300Z/platform_observation.json)记录了 `tianyan_sw` 36 比特、`tianyan_swn` 16 比特、`tianyan_tn` 30 比特、`tianyan_s` 5000 比特、`tianyan_sa` 200 比特。它们分别适合全振幅、含噪密度矩阵、张量网络、Clifford／稳定子、单振幅任务。上述数值是当日页面显示能力；实际权限、线路限制、shots、配额和并发需在新运行时核验。文档与页面对部分上限存在差异。

## 2. 环境与本地理想调用

以下命令均从 WSL 原生项目根执行：

```bash
cd /home/yuxuan/projects/Q-Fintelligence-Algorithm-Achievement
bash 05_code/env/run-in-experiment-env.sh python -c \
  'import importlib.metadata; print(importlib.metadata.version("cqlib"))'
```

本地 Bell 理想概率与可重放采样示例，不会登录平台：

```bash
bash 05_code/env/run-in-experiment-env.sh python -B - <<'PY'
from cqlib import Circuit
from cqlib.simulator import StatevectorSimulator

circuit = Circuit.load("H Q0\nCX Q0 Q1\nM Q0\nM Q1")
sim = StatevectorSimulator(circuit, omp_threads=1)
print(sim.probs())
print(sim.sample(shots=1024, rng_seed=20260906))
PY
```

理想概率应为 `00 ≈ 0.5`、`11 ≈ 0.5`，其余为 0。采样计数是有限 shots 的随机结果。`probs()` 返回全状态概率，不根据终端 M 自动裁剪；部分测量应显式边缘化或核对 `measure()` 的接口。一般线路需建立物理 Q 编号与输出 bitstring 的对应关系，特别是稀疏编号、反向测量和部分测量；可参考 [批量运行中的 oracle 位序转换](run_noise_pilot.py)。SDK 恒等门需带时长，例如 `I Q0 0`。

cqlib 1.3.11 也导出 Torch `SimpleSimulator`，但当前环境未安装 PyTorch，这个入口只做过接口核查。当前已验收入口使用 StatevectorSimulator；本地含噪由本工作区密度矩阵引擎实现，完整通道公式见 [本地链路说明](README.md)。

## 3. 本地含噪文件接口

为新实验分配 runId/dataEpoch 并记录运行身份，在新的 `04_experiments/runs/NEW_RUN/LOCAL_CASE/` 内准备以下两个文件。

`data.qcis`：

```text
X Q0
M Q0
```

`config.json`：

```json
{
  "schemaVersion": "qf.local-noise-config.v1",
  "shots": 1024,
  "seed": 20260906,
  "rules": [
    {
      "channel": "depolarizing",
      "p": 0.2,
      "qubits": [0],
      "gates": ["X"],
      "position": "after_gate"
    }
  ]
}
```

执行：

```bash
bash 05_code/env/run-in-experiment-env.sh python -B \
  05_code/simulation/local_sim_run.py \
  04_experiments/runs/NEW_RUN/LOCAL_CASE
```

程序生成 `result/run.json` 和 `result/data.json`，包含父输入 SHA、概率、计数、shots、seed、位序和密度矩阵；已存在的结果目录会拒绝覆盖。该配置的精确概率为 `P(0)=0.1, P(1)=0.9`。本地文件接口支持 shots 1—5000、最多 10 比特；首批数据在最多 6 比特范围内完成。

本地规则用大写门名和 `channel/p` 字段。云端规则使用下节的 `noise/rules` 结构，应按已核验语义转换。16 比特 complex128 稠密密度矩阵仅单矩阵即需 64 GiB，远端 16 个 worker 的设置需与每个本地任务的内存开销共同考虑。

## 4. 云端账户与受控 SDK 会话

凭据从工作区根目录 `.env` 的 `TIANYAN176_CONNECTION_KEY` 读取，仅供运行时使用。[执行器](tianyan_swn_sdk_once.py)与[现有加载器](../source/workers/quantum/src/qf_quantum_worker/qas30_production_transport.py)共同校验：文件为当前用户拥有的普通文件、权限 0600、单硬链接、大小 1—64 KiB、Git 忽略且未跟踪；全部满足后由加载器取值。文档、命令行、输入 manifest、日志与回执只记录凭据名称，不记录其值或认证令牌。

已验证的链路如下：

1. 新运行冻结身份、有效任务授权、请求参数和实现 SHA。
2. [login_once](../source/workers/quantum/src/qf_quantum_worker/qas30_tianyan.py)单次登录，令牌只留在内存；使用 `auto_login=False`。
3. 发现目标设备，并核验账户可见状态。
4. SDK `submit_experiment` 序列化请求；[BoundSdk / Exchange](tianyan_swn_sdk_once.py)接管传输，逐次写入持久意图和资源快照。
5. 唯一 Query ID 落盘后，只查询该 ID；原始响应先保存，再生成验证后的结果。

**原 cqlib 1.3.11 请求层有自动重试和 401 后重新登录行为。** 本工作区提交采用上述覆写层，关闭自动重试与重定向，以满足一次任务仅提交一次的合同。下面的 SDK 片段均假定 `platform` 已是绑定该后端、当前授权及冻结请求的受控实例；不能将它们当作绕过受控入口的独立登录脚本。

本机已验收的 [HTTPS 传输](../diagnostics/governed_https_proxy.py)使用系统环境中一致的 `HTTPS_PROXY/https_proxy`，并限定为无认证的 HTTP 回环 CONNECT 代理端口 7897。该约束属于本机传输实现。迁移到远端时应配置并验收适合远端的单次 HTTPS 传输，保持 TLS 验证和回执合同。

## 5. 普通云端仿真请求

接口参数示例：

```python
query_ids = platform.submit_experiment(
    "H Q0\nCX Q0 Q1\nM Q0\nM Q1",
    name=run_id,
    num_shots=1024,
    machine_name="tianyan_sw",
    is_verify=True,
)
```

提交字段映射：QCIS 字符串变为 `circuit` 数组，`machine_name` 变为 `computerCode`，`num_shots` 变为 `shots`。普通理想调用省略 `noise` 与 `rules`。

普通云历史成功证据见 [r0021 实验报告](../../99_archive/runs/r0021/experiment_report.md)和[独立复核](../../99_archive/runs/r0021/validation/independent-recheck.json)：95 个任务、95 个 Query ID、450,500 shots。它们是既有结果，当前文档整理未重新提交普通云任务。

本工作区旧 [tianyan_sw 退役记录](../../99_archive/runs/index/tianyan_sw_retirement.json)封存了既有 QAS30 活动，旧 `run_qas30_tianyan_sim.py`、`run_qas30_tianyan_sw_terminal.py` 和 `run_qas30_tianyan_sw_final.py` 会检查该记录。它们用于历史审计，不能作为新任务的执行入口。

当前 `tianyan_swn_sdk_once.py` 固定允许 `tianyan_swn`，也不能直接用它运行上面的普通仿真示例。后续普通云实验需先核验既有退役约束与新任务授权范围，再在新入口中复用通用认证、单次传输和回执校验，单独绑定 `tianyan_sw` 的请求与冻结合同；保留旧运行的封存记录，不能仅通过更换入口绕过退役约束。这是目前普通云端复用尚需补齐的适配工作，本地理想仿真可直接使用第 2 节。

## 6. 含噪云端请求：已成功的配置

2026-09-08补充核验：当前 `tianyan_swn` 接口在QCIS字符串末尾带换行时可复现运行失败；[四项单因素控制](../../04_experiments/runs/cloud_noise_syntax_20260908_v6/README.md)验证了单比特和六比特的差异。新请求应在冻结前执行 `qcis = qcis.rstrip("\r\n")`，登记原输入SHA与该格式变换。这里只移除QCIS字符串内的末尾行结束符，JSON规范文件的末尾换行按原合同保留。176账户凭据已验证可访问该仿真机，287专属凭据按本任务仅用于287权限。

```python
noise = [
    {
        "id": 0,
        "noise_type": "depolarizing",
        "data": {"prob": 0.2, "num_qubits": 1},
    }
]
rules = [
    {
        "noise_id": 0,
        "add_type": 0,
        "gates": ["x"],
        "qubits": [0],
    }
]

query_ids = platform.submit_experiment(
    "X Q0\nM Q0",
    name=run_id,
    num_shots=1024,
    machine_name="tianyan_swn",
    is_verify=True,
    noise=noise,
    rules=rules,
)
```

这里的 `noise.id` 与 `rules.noise_id` 对应；SDK 将 `rules` 写入请求体的 `nm`，`noise` 原样传递，后端写入 `computerCode`。此配置的 `add_type=0` 表示指定门及比特，云端门名为小写 `x`。当前教程还定义 `add_type=1` 为指定门的全比特规则、`add_type=2` 为读出规则；本次成功调用只验证了上述 `add_type=0` 配置。

该退极化参数按 `ρ → (1-p)ρ + pI/2` 的本地模型计算，X 后 p=0.2 得到 P(0)=0.1。实际结果：

| 项目 | 已保存证据 |
| --- | --- |
| runId | swn_sdk_once_20260906T132623Z |
| Query ID | 2096591449966673921 |
| 提交 / 查询 | 1 次提交 / 同 ID 查询 2 次 |
| 1024 shots | 0=110，1=914 |
| 实测 P(0) | 0.107421875 |
| 验收 | ID、位序、原始计数、概率、SHA 及独立复核通过 |

[完整报告](../../04_experiments/runs/swn_sdk_once_20260906T132623Z/report.md) · [原始返回](../../04_experiments/runs/swn_sdk_once_20260906T132623Z/responses/query_02.raw.json) · [独立复核](../../04_experiments/runs/swn_sdk_once_20260906T132623Z/independent_review.json)。

### 复用现有单次探针

[执行器](tianyan_swn_sdk_once.py)当前固定为 **1 条 X/M 线路、1024 shots、p=0.2 的单比特退极化、最多 20 次查询**，尚未提供通用配置 CLI 或自动准备命令。再次做同配置连通性试验时，准备一个新的活动运行目录，按以下实际合同生成文件：

| 文件 | 必需内容与参考 |
| --- | --- |
| `run_identity.json` | 新 runId/dataEpoch、源提交与工作区提交、后端、执行模式、状态；[结构参考](../../04_experiments/runs/swn_sdk_once_20260906T132623Z/run_identity.json) |
| `authorization.json` | `qf.swn-sdk-authorization.v1`；runId、sourceCommit 一致；target 为 tianyan_swn；有效任务授权及 `authorized: true`；LOGIN/DISCOVER/SUBMIT_ONCE/QUERY_EXISTING；maxSubmissions=1、maxShots=1024；有效起止时间 |
| `runtime.json` | Python/SDK 版本、SDK 源码 SHA、传输方式；[结构参考](../../04_experiments/runs/swn_sdk_once_20260906T132623Z/runtime.json) |
| `offline_serialization_check.json` | fake exchange 验证的实际 SDK 请求、版本、无网络结论 |
| `local_reference.json` | 对应本地参数、精确概率、实现 SHA |
| `freeze.json` | `requestSha256`、`implementationHashes` 和 `inputHashes`；[结构参考](../../04_experiments/runs/swn_sdk_once_20260906T132623Z/freeze.json) |

授权应来自当前任务已有的有效授权范围；示例文件中的历史授权文字和时间不自动适用于新任务。冻结请求摘要按执行器 `sha(canonical(expected_submit(new_run_id)))` 生成；`canonical` 是 UTF-8、键排序、紧凑 JSON、禁止 NaN、末尾一个换行。输入与实现文件摘要按实际文件字节生成，不应沿用旧 runId 对应的请求 SHA。

准备与离线检查通过后执行：

```bash
bash 05_code/env/run-in-experiment-env.sh python -B \
  05_code/simulation/tianyan_swn_sdk_once.py \
  --run 04_experiments/runs/NEW_RUN
```

`NEW_RUN` 是新建且完成冻结的目录占位符。历史成功目录含有已消费的登录和提交意图，不能重跑。要更换线路、shots、通道、规则或进行批量实验，应创建新的版本化执行入口与合同，并保留已执行代码快照。

## 7. 查询、原始结果与异常恢复

取得并持久化完整 Query ID 后，单次查询请求为：

```python
payload = platform._send_request(
    platform.QUERY_EXP_PATH,
    method="POST",
    data={"query_ids": [persisted_query_id]},
)
```

这段调用也要求受控实例。现有探针在同一进程中完成有界轮询，首次立即查询，后续间隔 5 秒；跨会话查询恢复尚未提供独立 CLI。SDK 原 `query_experiment` 自带循环与异常日志，不用于替代本工作区的一次查询合同。

结果路径为 `payload["data"]["experimentResultModelList"]`。本次空列表表示待完成；最终单行结果以 `experimentTaskId` 绑定 Query ID，`resultStatus` 包含首行测量头和后续逐 shot 样本。部分字段可能为 JSON 字符串，解析后再验证：

- Query ID 数量、唯一性及与提交回执的绑定；使用保整数解析方式并以字符串保存 ID，避免 JavaScript 大整数精度损失。不要先用原生 `JSON.parse` 把数字 ID 转为 Number，再转成字符串。
- 测量头与约定物理比特一致；每行长度、0/1 取值正确，样本数等于 shots。
- counts 和等于 shots；概率是有限的 [0,1] 数值、归一化且与原始计数一致。
- 只有完整结果通过校验才生成成功状态。原始回执保留，清洗／比较结果另存。

| 情况 | 处理 |
| --- | --- |
| 空结果列表 | 只查询已保存的完整 ID，按冻结的间隔和次数继续 |
| 提交超时、无 ID、部分 ID、重复 ID、回执落盘失败 | 保存未知状态，停止提交重放，先做本地对账 |
| 已知 ID，但查询中断或超时 | 保留结果待查状态，后续仅恢复该 ID 的查询 |
| shots、位序或概率不一致 | 保留原始响应并记录偏差，完成核查后再纳入分析 |
| 401、设备不可见、状态不可用或资源门禁失败 | 记录失败阶段，修复条件后按相应状态恢复；不由 SDK 自动重登并重交 |
| 程序提示旧 tianyan_sw 已退役 | 停止旧入口外调；核验退役约束与新任务授权范围后，再建立第 5 节的独立冻结合同 |

## 8. 批量实验如何复用

本地／远端实验 worker 已配置并验收 **16 并发**。云端 `tianyan_swn` 新完成13批64条参考，每批最多5条，串行提交并按原ID轮询。此范围核验了本轮批量执行；平台并发上限和账户吞吐量仍由新的资源观察与合同确定。

批量组织时按独立输入分块：理想基线、本地含噪、云端抽样核对分别推进；每个任务先持久化身份和参数，再提交，提交与结果查询解耦。已就绪的块可以入队，不必等待所有组齐备。每个云端写动作仍由执行器采集 15 秒内资源快照并绑定唯一意图。

需要扩展通道时，先对单门、Bell、稀疏位序和部分测量小例做语义核对。当前翻转概率方向、阻尼多参数组合、相关多比特噪声、读出矩阵与编译顺序尚未全部通过云结果对齐；文档中部分 Pauli／读出示例存在内部不一致。已验证的退极化配置可以作为后续对齐起点。

## 9. 本地复核命令与文档来源

以下测试使用本地 fixture / fake exchange，不会提交云任务：

```bash
bash 05_code/env/run-in-experiment-env.sh python -B -m unittest discover \
  -s 05_code/checks/tests -p test_swn_sdk_once_20260906.py -v
bash 05_code/env/run-in-experiment-env.sh python -B -m unittest discover \
  -s 05_code/checks/tests -p test_local_noise_simulator_20260906.py -v
```

当次云 SDK 15 项测试、本地含噪 25 项测试均已通过。SDK 升级或修改调用合同后，应重新检查序列化、重试行为和结果格式。

- [官方云平台与含噪参数教程](https://qc.zdxlz.com/mkdocs/zh/cqlib/04-cloudPlatform.html)
- [官方 cqlib 内置仿真机教程](https://qc.zdxlz.com/mkdocs/zh/cqlib/05-simulator.html)
- [官方图形化编程指南](https://qc.zdxlz.com/mkdocs/zh/part4/graphic_lab.html)
- [中电信天翼云密度矩阵含噪指南](https://www.ctyun.cn/document/11096137/11096959)：专用 SIF 镜像与 config.json/data.qcis 文件链路。
- [本地文档来源记录](../../04_experiments/runs/noise_sim_reproduction_20260906T124300Z/documentation_sources.json)、[安装 SDK 核查](../../04_experiments/runs/noise_sim_reproduction_20260906T124300Z/sdk_observation.json)、[本地复现报告](../../04_experiments/runs/noise_sim_reproduction_20260906T124300Z/report.md)。

本指南以固定 SDK 版本、当日观察和已归档回执为依据。升级版本、换账户或换后端后，重新做相应的小规模接口核验并记录新结果。
