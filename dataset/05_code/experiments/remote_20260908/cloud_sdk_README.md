# 云模拟参考包 SDK

本模块使用真实 **cqlib 1.3.11** 将明确线路、参数、目标和噪声配置序列化为平台请求，使用普通用户进程直接通过验证证书的TLS连接 `qc.zdxlz.com`。执行身份为 `e01_e07_remote_20260907T160709Z`；参考包为 `E07_sdk_reference_package`。

入口支持普通模拟 `tianyan_sw` 和含噪模拟 `tianyan_swn`。每个原子批1—5条、每条1024 shots；每个后端至多256条／262144 shots，两后端合计至多524288 shots。这些额度属于独立云端参考包，成本归入该包。E07股票任务复用E03缓存的预算保持原合同。

`tianyan176` 与 `tianyan-287` 只提供设备列表和配置读取，供双目标线路预制绑定设备资料。云模拟提交要求精确模拟后端名称。旧QAS30运行身份和封存入口继续保留。

## 文件与运行准备

- [cloud_sdk.py](cloud_sdk.py)：实际SDK序列化、TLS传输、持久账本及CLI。
- [cloud_sdk_schema.json](cloud_sdk_schema.json)：冻结包Schema。
- [test_cloud_sdk.py](test_cloud_sdk.py)：使用本地fake exchange，覆盖真实SDK序列化、跨进程竞争、预算与异常恢复。
- 主campaign：`04_experiments/runs/e01_e07_remote_20260907T160709Z/campaign.json`。

远端CPU Python环境须包含 `cqlib==1.3.11` 和 `jsonschema`。运行时读取 `~/Downloads/.env` 的精确凭据名：模拟器和176资料使用 `TIANYAN176_CONNECTION_KEY`，287资料使用 `TIANYAN287_CONNECTION_KEY`。文件须为普通用户所有、0600、单硬链接、1—65536字节、非符号链接、未被Git跟踪。读取前后核对文件身份；凭据及登录令牌仅留在内存，日志保留认证状态和凭据名称。

`describe` 完全在本地读取SDK版本及文件SHA，供根代理建立最终冻结单据：

```bash
bash 05_code/env/run-in-experiment-env.sh python -B \
  05_code/experiments/remote_20260908/cloud_sdk.py describe
```

主冻结包字段如下；SHA和时间由实际文件及授权生成：

```json
{
  "schema_version": "qf.cloud-sdk-reference-package.v1",
  "package_id": "E07_sdk_reference_package",
  "campaign_id": "e01_e07_remote_20260907T160709Z",
  "campaign_sha256": "ACTUAL_CAMPAIGN_FILE_SHA256",
  "source_commit": "ACTUAL_CAMPAIGN_SOURCE_COMMIT",
  "authorized": true,
  "issued_at": "ACTUAL_AUTHORIZATION_START_UTC",
  "expires_at": "ACTUAL_AUTHORIZATION_EXPIRY_UTC",
  "allowed_actions": ["LOGIN", "DISCOVER", "READ_CONFIG", "SUBMIT", "QUERY"],
  "ledger_root": "/home/admin/.local/share/qf-remote-experiments/campaigns/e01_e07_remote_20260907T160709Z/E07_sdk_reference_package/ledger",
  "sdk_source_sha256": "DESCRIBE_SOURCE_SHA256",
  "implementation_hashes": {
    "cloud_sdk.py": "DESCRIBE_IMPLEMENTATION_SHA256",
    "cloud_sdk_schema.json": "DESCRIBE_SCHEMA_SHA256"
  },
  "max_qubits": 6,
  "max_submit_requests": 512,
  "max_read_requests": 4096,
  "max_total_shots": 524288,
  "target_budgets": {
    "tianyan_sw": {"max_circuits": 256, "max_shots": 262144, "shots_per_circuit": 1024},
    "tianyan_swn": {"max_circuits": 256, "max_shots": 262144, "shots_per_circuit": 1024}
  },
  "incremental_spend_max": 0,
  "zero_cost_evidence": {
    "tianyan_sw": {"path": "evidence/sw_zero_cost.json", "sha256": "ACTUAL_EVIDENCE_SHA256"},
    "tianyan_swn": {"path": "evidence/swn_zero_cost.json", "sha256": "ACTUAL_EVIDENCE_SHA256"}
  }
}
```

所有示例中的 `ACTUAL_*`、`DESCRIBE_*` 需替换为真实值。`max_qubits`首轮设6，后续冻结可在10以内设定。各预算可以缩小；实际准备总量同时满足每后端和全包上限。`max_read_requests`累计包括每次显式登录、设备发现、配置读取和结果查询；一次查询CLI仅发送一次查询请求。

## 设备及零费用证据

在最终参考包冻结前，使用独立的 **E07_sdk_reference_observation** 观察包：Schema相同，`package_id`与`ledger_root`的对应段改为该名字，`allowed_actions`仅含 `LOGIN/DISCOVER/READ_CONFIG`，`zero_cost_evidence`可为 `{}`。独立观察账本使先前设备观察与最终提交包各自保持原SHA。

```bash
python -B 05_code/experiments/remote_20260908/cloud_sdk.py observe \
  --campaign CAMPAIGN_JSON --package OBSERVATION_PACKAGE_JSON \
  --mode quota --target tianyan_swn
python -B 05_code/experiments/remote_20260908/cloud_sdk.py observe \
  --campaign CAMPAIGN_JSON --package OBSERVATION_PACKAGE_JSON \
  --mode config --target tianyan-287
```

`--mode login`保存登录状态；`devices`保存实际设备行；`quota`读取同一官方SDK设备列表并保留返回的费用／配额字段；`config`读取指定硬件配置。现有SDK未暴露已核验的独立账户配额API，因此设备观察输出 `PENDING_ZERO_COST_VERIFICATION`，根代理依据当前账户及平台费用证据确认后冻结单据。

每个零费用单据包含：

```json
{
  "schema_version": "qf.cloud-zero-cost-evidence.v1",
  "status": "VERIFIED_ZERO_COST",
  "campaign_id": "e01_e07_remote_20260907T160709Z",
  "target": "tianyan_swn",
  "credential_name": "TIANYAN176_CONNECTION_KEY",
  "fee_per_shot": 0,
  "fee_per_circuit": 0,
  "reserved_free_shots": 262144,
  "observed_at": "ACTUAL_OBSERVATION_UTC",
  "valid_until": "ACTUAL_EVIDENCE_EXPIRY_UTC",
  "provider_observation_path": "provider_quota_observation.json",
  "provider_observation_sha256": "ACTUAL_SOURCE_SHA256"
}
```

单据路径相对包文件，来源路径相对单据；两者均须留在包文件所在目录树内。根代理可附加费用单位、账户范围和确认理由。单据要求零单次／单shot费用、有效期、足够覆盖该后端完整预算的免费shots预留及来源SHA。缺少证据、过期或SHA改变时，提交在联网前停止；提交准入前再次核验有效期。观察包及正式包一旦产生账本，其原文件保持冻结。

## 线路与参数

普通模拟批次示例：

```json
{
  "batch_id": "sw_001",
  "target": "tianyan_sw",
  "shots": 1024,
  "circuits": [
    {"circuit_id": "message_0001", "qcis": "RY Q0 {theta}\nM Q0", "measurement_order": [0]}
  ],
  "parameters": [["theta"]],
  "values": [[0.25]]
}
```

参数名采用cqlib的 `{theta}` 占位符；也可直接提供全部数值的QCIS并省略 `parameters/values`。SDK实际替换后的QCIS和完整请求体一同冻结。测量须位于线路末尾，`measurement_order`精确对应各M语句。QCIS支持H、Pauli、S/T及其逆、X2P/X2M/Y2P/Y2M、RX/RY/RZ、CX/CZ/SWAP、带时长I和M；首轮之外的门集按新实现版本核验。

含噪批次设 `target="tianyan_swn"`，增加明确的 `noise/rules`。已实际核验的单比特退极化格式为：

```json
{
  "noise": [{"id": 0, "noise_type": "depolarizing", "data": {"prob": 0.2, "num_qubits": 1}}],
  "rules": [{"noise_id": 0, "add_type": 0, "gates": ["x"], "qubits": [0]}]
}
```

SDK将`rules`写入`nm`，保留噪声参数。该模块的序列化和结果检查验证调用合同；通道数学语义及本地／云端对应关系在独立噪声对照中核验。不同通道的参数、矩阵方向和门插入位置须在实验包中明确记录。

## 准备、提交和恢复

```bash
python -B 05_code/experiments/remote_20260908/cloud_sdk.py prepare \
  --campaign CAMPAIGN_JSON --package PACKAGE_JSON --batch-file BATCH_JSON
python -B 05_code/experiments/remote_20260908/cloud_sdk.py submit \
  --campaign CAMPAIGN_JSON --package PACKAGE_JSON --batch-id sw_001
python -B 05_code/experiments/remote_20260908/cloud_sdk.py query \
  --campaign CAMPAIGN_JSON --package PACKAGE_JSON --batch-id sw_001
python -B 05_code/experiments/remote_20260908/cloud_sdk.py inventory \
  --campaign CAMPAIGN_JSON --package PACKAGE_JSON
```

`prepare`在本地序列化并预留整批预算；同后端线路ID唯一。不同进程通过同一冻结账本路径和文件锁协调，同批提交仅允许一次。执行器单次登录、读取目标状态、采样CPU及内存，然后持久化提交意图。门禁为CPU繁忙度<85%、可用内存≥768MiB，采样距提交≤15秒，写意图后再次检查新鲜度。各批可由根代理以独立进程有界并行；实际并发依据账户观察冻结，16个CPU worker与云端并发分别管理。

账本和原始回执持久化采用独占创建、fsync及原子替换。预算对准备、发送、未知及已完成批次累计；未知结果保留完整预约。所有批次Query ID在全包内唯一，采用Python整数解析后以十进制字符串保存。

| 状态 | 操作 |
|---|---|
| PREPARED | 完整冻结及费用证据通过后，可提交该批一次 |
| QUERY_ID_PERSISTED / PENDING | 在新进程中执行query，仅查询原ID |
| COMPLETED | 本地检查保存的结果SHA，返回完成状态 |
| UNKNOWN_SUBMIT_OUTCOME | 保留预算并停止全包新提交，根代理对账 |
| RESULT_INVALID | 保留原始响应及预算，根代理核对ID、位序、shots或概率 |
| NOT_SENT_RESOURCE_EXPIRED | 意图落盘后资源快照过期，保留该批身份与预约 |

若提交响应已落盘而进程在Query ID回执持久化阶段中断，显式运行 `reconcile --batch-id ...`：只读取原始提交响应、HTTP状态与请求SHA，在完整唯一ID校验通过后恢复查询身份。没有完整回执／ID、部分ID或重复ID的情况保持未知；此命令不发起网络请求。硬件任务提交、自动重试、重定向与401后自动登录均不在入口中。

结果验证逐行检查Query ID别名一致、原始测量头、0/1样本、shots总数和概率；批内返回顺序可以变化。输出bitstring左至右列顺序为 `bitstring_columns_left_to_right`，金融／QAOA解码应使用此显式映射。原始响应、逐ID结果和状态账分开存储。`REAL_CLOUD_SIMULATOR_RESULT`仅在完整原始样本通过后生成。

## 本地合同检查

```bash
bash 05_code/env/run-in-experiment-env.sh python -B -m unittest discover \
  -s 05_code/experiments/remote_20260908 -p test_cloud_sdk.py -v
```

测试使用临时目录和fake exchange，不加载真实凭据、不登录平台。覆盖真实SDK参数替换、双模拟器请求、硬件提交拒绝、1—5条批次、跨进程恰好一次声明、全包ID唯一、费用门禁、资源新鲜度、冻结SHA、预算预约、跨进程查询、部分／未知回执、结果字节变化和直接TLS证书验证。
