# 双目标真机恢复与首提交

[hardware_recovery.py](hardware_recovery.py)监测`tianyan176`与`tianyan-287`，在设备恢复、当前物理映射及免费门禁通过后，将已冻结预制线路送入真实SDK提交链。每个原子批固定5条、每条1,024 shots；线程池同时推进多个独立原子批。每个目标的线路预算为500—1,000条，并发度由冻结授权与当前资源共同限制。

本实现使用本工作区已有的`cloud_sdk.py`治理工具与cqlib 1.3.11序列化器，通过一次性TLS请求完成提交。授权合同由[hardware_recovery_schema.json](hardware_recovery_schema.json)验证，凭据继续由既有安全加载器在普通用户内存中使用。所有硬件观察、冻结、intent、回执和结果写入该硬件包的独立ledger。

## 冻结身份

主campaign为`e01_e07_remote_20260907T160709Z`。硬件授权以`qf.hardware-recovery-authorization.v1`为Schema，`package_id`以`E07_hardware_recovery_`开头。`campaign_sha256/source_commit/workspace_commit/run_id/data_epoch`须来自实际授权及文件；`implementation`使用交付位置执行`describe`得到的完整对象。实现或SDK字节变化后须使用新的冻结身份。

`ledger_root`必须严格等于主campaign的`remote_root / package_id / ledger`。`preproduction.manifest_path`绑定已经预制的`hardware_preproduction_v2/manifest.json`，`manifest_sha256`绑定原始字节。该包保存1,000条逻辑线路、各目标1,000条参考QCIS和400个原子批。硬件包读取这些实体，并在独立ledger保存派生映射与谱系。

自动运行需要`LOGIN/DISCOVER/READ_CONFIG/PREPARE/SUBMIT/QUERY`动作授权，以及明确的`issued_at/expires_at/authorization_basis`。常用冻结参数如下；预算与有效期由当前授权生成，不能在既有包中原地扩大。

| 参数 | 取值与含义 |
|---|---|
| `target_budgets.<target>.max_circuits` | 每目标1,000条，完整覆盖预制实验族 |
| `target_budgets.<target>.shots_per_circuit` | 1,024 |
| `target_budgets.<target>.max_shots` | 每目标1,024,000，与线路数相乘守恒 |
| `target_budgets.<target>.max_pending_batches` | 200；属于本活动队列预算 |
| `max_total_shots` | 2,048,000，等于两目标预算之和 |
| `max_submit_workers` | 16；代码允许1—32，并根据CPU affinity及可用内存降低 |
| `max_submit_batches_per_tick` | 400 |
| `max_query_batches_per_tick` | 400 |
| `max_read_requests` | 累计显式登录、设备、配置与Query ID读取预算，至多200,000 |
| `calibration_max_age_seconds` | 3,600；仅用于首次本地准备的观察时效 |
| `fee_max_age_seconds` | 1,800；每个tick自动刷新免费证据 |
| `incremental_spend_max` | 0 |

`max_pending_batches`和线程数是活动自身的上限，不表示供应商承诺的账户容量。供应商返回新的容量限制、收费状态或校准状态时，该目标在下一次准入处停止。

## 无人值守运行

交付目录中需要本模块、Schema、`cloud_sdk.py`及`quantum_preproduction.py`和它们已有的导入依赖。运行Python须包含冻结的cqlib、numpy和jsonschema。先在实际交付目录执行：

```bash
python -B hardware_recovery.py describe
```

本轮已生效授权登记于`authorization.json`，随后运行以下入口。示例中的`campaign.json`和`authorization.json`须指向实际冻结文件；命令本身不创建授权。

```bash
python -B hardware_recovery.py validate --campaign campaign.json --package authorization.json
python -B hardware_recovery.py tick --campaign campaign.json --package authorization.json
python -B hardware_recovery.py inventory --campaign campaign.json --package authorization.json
```

`tick`是一个有界周期：取得独占调度锁，观察两个目标，刷新免费证据，为恢复目标冻结线路，查询本包已有ID，再有界并发首提交剩余批次。已经校准中的设备输出`WAITING_DEVICE`。没有免费证据的目标输出`WAITING_GATE`及具体代码，同时继续处理另一个目标。[hardware_watch.py](hardware_watch.py)按冻结周期持续调用该入口；远端supervisor登记进程与CPU、内存、时限。重复启动返回`SCHEDULER_ALREADY_RUNNING`，不会争用队列。

细分入口便于独立审查。`observe`输出完整观察文件路径，`fee`据该观察生成费用单据，`prepare`冻结该目标的完整线路预算：

```bash
python -B hardware_recovery.py observe --campaign campaign.json --package authorization.json --target tianyan176
python -B hardware_recovery.py fee --campaign campaign.json --package authorization.json --observation OBSERVATION_JSON
python -B hardware_recovery.py prepare --campaign campaign.json --package authorization.json --target tianyan176 --observation OBSERVATION_JSON
python -B hardware_recovery.py submit --campaign campaign.json --package authorization.json --batch-id tianyan176_atomic_000
python -B hardware_recovery.py query --campaign campaign.json --package authorization.json --batch-id tianyan176_atomic_000
python -B hardware_recovery.py reconcile --campaign campaign.json --package authorization.json --batch-id tianyan176_atomic_000
```

`reconcile`只检查原始提交响应及请求SHA，恢复完整且唯一的既有Query ID，不联网提交。没有完整原始回执的未知提交保持停止。

## 免费门禁

已核验的cqlib `BasePlatform`将`isToll=1`解释为`free`、`isToll=2`解释为`paid`；设备`status=0`解释为运行中。依据为[供应商固定提交源码](https://gitee.com/cq-lib/cqlib/blob/0d07e80a87fa65b461ec74a033f11f34150d5b1c/cqlib/quantum_platform/base.py)及当前安装`base.py`的SHA-256：`d9dd0cae3e793809363b5fd705ec590a63fd32ddd020f276e331b30c2a2c5447`。SHA变化时费用解释失败关闭。

当目标的认证SDK设备行返回`isToll=1`，tick自动生成`SDK_FREE_DEVICE`单据，保存设备观察、语义来源SHA及有效期，并在每次写入前重新核对该标志。`reserved_free_shots`表示`LOCAL_CAMPAIGN_SHOT_CAP`，覆盖该目标全体冻结线路及未知结果；`provider_numeric_quota=null`如实表示该接口没有返回数值账户配额。

`fee_evidence/<target>.json`是当前单据指针；每次刷新另存带时间戳的不可变证据，提交前再冻结一份到`submit/<batch>.fee.json`。可以附加当前账户界面证据。明确账户免费额度方式`ACCOUNT_FREE_QUOTA`必须保存认证界面和SDK来源，且实时数值额度至少覆盖整个冻结目标预约；`PROMOTIONAL_UNMETERED`也需要当前账户界面及SDK来源。两种手工证据都要求零shot/线路费用与短有效期。

## 当前校准、映射和证据

首次准备读取恢复时的完整校准配置。原参考QCIS若满足当前活动物理比特及耦合边，则保留其字节。失效参考映射使用确定性的六顶点子图嵌入：保留每个门和全部数值参数，只按一一对应关系重命名Q标签，并验证反向重命名还原原始字节。搜索上限为250,000个状态；每份派生线路登记原QCIS SHA、新QCIS SHA、物理重命名、逻辑到物理映射和预制SDK等价误差。原始预制文件保持原字节。

每次真实写入再次读取完整当前校准，验证所有物理门与测量列，保存`<batch>.calibration.json`，再读取设备与费用状态、采样资源。校准、设备及资源观察在最终提交边界均须不超过15秒；CPU繁忙度须低于85%，可用内存至少768 MiB。冻结意图记录当前校准SHA、资源与费用证据，并执行fsync后才发出一次请求。

若首次准备之后当前耦合图再次变化，只有仍满足当前校准的既有冻结QCIS可以发送。失效的未发送映射返回`CURRENT_PHYSICAL_MAP_INVALID`或具体物理门禁错误，未发送范围在新的运行身份下重新绑定。既有intent、ID与预算保持原身份。

## 状态与停止规则

| 状态 | 后续动作 |
|---|---|
| `PREPARED` | 本目标门禁通过后首提交一次 |
| `SUBMIT_INTENT_DURABLE` | 同一调度进程中的在途批继续；进程重启后作为未知意图停止该目标 |
| `QUERY_ID_PERSISTED / PENDING` | 只查询本包持久化的原ID |
| `COMPLETED` | 完整原始shots、测量位序、概率和SHA通过，归档有效结果 |
| `PROVIDER_TERMINAL_FAILURE` | 原Query请求与原始回执证明这些ID运行失败，保留零有效shots并停止该目标新提交 |
| `UNKNOWN_SUBMIT_OUTCOME` | 保留全额预约，停止该目标新提交；独立审查原回执 |
| `RESULT_INVALID` | 保留原始响应，停止该目标新提交 |

并发过程中已经发送的独立批次继续接收并落盘回执；出现未知、部分ID、重复ID或回执落盘异常后，该目标新的写入准入停止。Query ID在全硬件包内唯一。

`inventory`分别返回每个目标的`prepared/attempted/accepted/terminal_valid/terminal_failed/sticky_batches`。`attempted`包含有持久意图或未知结果的线路；`accepted`必须有完整唯一Query ID；`terminal_valid`必须完成整批的shots与SHA检查。结果分别标记`REAL_TIANYAN176_RESULT`或`REAL_TIANYAN287_RESULT`，并保留`ACTIVE/NOT_RELEASED`归档与发布边界。

HTTP 200、`code=1`并明确列出全部原ID运行失败的响应，须与当前Query请求SHA、原始响应SHA及回执绑定后才能归为`PROVIDER_TERMINAL_FAILURE`。已经核验的失败ID不重复查询。普通网络或读取错误继续保留原ID的可查询状态。

## 本地验证

```bash
bash 05_code/env/run-in-experiment-env.sh python -B -m unittest discover \
  -s 05_code/experiments/remote_20260908 -p test_hardware_recovery.py -v
```

测试使用临时目录与fake transport、实际cqlib序列化，覆盖500条无人值守首提交、多个原子批在途、收费目标等待、当前校准更新、六顶点物理重命名、SDK原生预制线路、预算、费用/资源过期、未知/部分/重复ID、意图中断、回执对账、Query ID与shots守恒。测试不读取真实凭据或发起平台请求。
