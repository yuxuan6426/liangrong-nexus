# 量融智枢算法软件 2.1.0 接口

软件提供已安装 Python 包 `qf_algorithm`、统一命令 `qf-algorithm`、兼容命令 `qf-reproduce` 和八本 Notebook。Python 3.11 为受验收环境。数值核心采用已归档源码：VAR–FEVD、量子特征、图学习头、因子风险、QUBO、固定持仓数 XY–QAOA、显式密度噪声和配对统计；逐文件父 SHA 与适配说明位于 [provenance/imports.json](provenance/imports.json)。

## 安装与数据定位

以下命令在交付根目录执行，软件目录为 `software`；在本工作区对应目录为 `05_code/software_delivery/v4/software`。已有 Python 3.11 环境可直接安装。完整锁定环境使用随包依赖锁。

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r software/requirements.lock
.venv/bin/python -m pip install --require-hashes --no-deps -r software/requirements-notebooks.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation './software[notebooks]'
.venv/bin/qf-algorithm --version
export QF_DATA_ROOT="$(pwd)"
.venv/bin/qf-algorithm verify --data-root "$QF_DATA_ROOT"
```

验收采用 Python 3.11 的锁定依赖环境。`DataLayout.resolve()` 支持：工作区/全量交付根目录（存在 `04_experiments/runs`）；传统软件数据目录（存在 `campaign/quantum_freeze.json`）；归档运行目录（存在 `experiment_registry.json` 与 `remote_results`）；以及该运行的 `remote_results` 目录。也可将完整包根作为 `--data-root`。自动定位首先使用 `QF_DATA_ROOT`，随后在当前目录及安装位置的祖先中识别上述目录结构。

计算核心安装在标准 site-packages，使用普通 Python import。数据和软件安装位置相互独立。完整数据复核需要保留全量交付目录内的原路径与文件字节。

## 完整方法链

```bash
qf-algorithm run --output-dir outputs --run-id demo_001
qf-algorithm run --frozen --data-root "$QF_DATA_ROOT" --output-dir outputs --run-id frozen_001
qf-algorithm normalize --output normalized.json
qf-algorithm run --input normalized.json --output-dir outputs --run-id input_001
qf-algorithm run --risk-mode quantum_specific --output-dir outputs --run-id risk_001
qf-algorithm run --config software/configs/default.json --run-id config_001
```

```python
from qf_algorithm.pipeline import run_pipeline
result = run_pipeline(
    "normalized.json", output_dir="outputs", run_id="python_001",
    seed=2026090902, shots=1024, epochs=40, risk_mode="factor",
    risk_lambda=1.0, cost=0.001, qaoa_gamma=0.6, qaoa_beta=0.25, qaoa_mode="optimize",
)
print(result["summary"])
```

共享配置对象为 `qf_algorithm.RunConfig`。JSON版本为 `qf.run-config.v2`，字段与 `run_pipeline()` 参数一致；`RunConfig.from_json(path).as_kwargs()` 可直接传入Python调用。命令行显式参数覆盖配置字段，所有相对路径按当前执行目录解析。未知配置字段、无效seed/shots/epochs、输入模式冲突和风险模式错误会被拒绝。

`run` 为有界六资产集成入口：126期风险窗口、六坐标量子特征、训练数据拟合的标准化、显式梯度图学习头、固定 `K=3` 的组合目标和六个原目录 QAOA 候选。均值学习默认40轮；优化模式各候选以输入γ/β为初值，执行18次以内COBYLA目标评估，初始信赖域半径0.35；固定模式直接使用输入角度。随后执行同一低噪声密度模型及有限shots采样。优化结果保存实际nfev、原始status/message、参数及每次目标求值序列；`optimizer_success`表达优化器自身的终止条件。

### 有效参数与覆盖优先级

| 参数 | 完整链默认 | 范围与单位 | CLI |
|---|---:|---|---|
| `seed` | 2026090902 | 整数0—4294967295 | `--seed` |
| `shots` | 1024 | 整数1—100000，每候选 | `--shots` |
| `epochs` | 40 | 整数1—200，收益头训练轮次 | `--epochs` |
| `risk_mode` | factor | factor/shrinkage/quantum_specific | `--risk-mode` |
| `risk_lambda` | 1.0 | 有限实数0—100 | `--risk-lambda` |
| `cost` | 0.001 | 有限实数0—0.01；10基点=0.001 | `--cost` |
| `qaoa_gamma` | 0.6 | 有限实数[−π,π]，弧度 | `--qaoa-gamma` |
| `qaoa_beta` | 0.25 | 有限实数[−π,π]，弧度 | `--qaoa-beta` |
| `qaoa_mode` | optimize | fixed/optimize | `--qaoa-mode` |

实数参数拒绝布尔、NaN、Infinity和越界数值。输入角度接受上述范围，优化器内部角度保留真实搜索值。CLI优先级为默认值、JSON配置、显式参数；相对路径按启动目录解释。旧`qf.run-config.v2`文件省略新增字段时继承默认值。

`run_topic()`新增同名参数；`risk_lambda=None/cost=None`继承冻结实例，随包首例`B01_L0.1`有效λ为0.1、cost为0.001，角度默认[0.6,0.25]、模式默认fixed。Bridge使用风险系数和成本；QAOA/QAS及quickstart可使用QAOA参数。其他专题或review显式提供不适用参数时给出明确校验错误。有效参数贯通经典参照、穷举、QUBO、Ising、QCIS和计数指标，并参与请求身份。

默认协方差为原因子估计 `Lambda @ F @ Lambda.T + diag(d)`。`risk_mode="shrinkage"` 使用原 Ledoit–Wolf 估计；`risk_mode="quantum_specific"` 使用原 `stock_finance.risk_head` 公式：从下一开盘至随后开盘的收益创新中减去最小二乘因子投影，以残差平方训练冻结量子读出的 SGD 回归头；保留同一因子项并将特定方差截断到 `1e-8`。特定风险单位为单期简单收益率方差。

本地学习代理使用原 QAS30 标准化岭回归与逐候选留一验证选择正则系数。在完整方法链中，前四个候选的本地密度模型目标作为拟合标签，其余两个候选报告留出误差；输出全部候选的预测分数和严格五候选组合。此路径的决定来源为 `LOCAL_LEARNED_PROXY`，外部调用数为零。

冻结输入方法链从原 `derived/stock_v1` 行情分片选择首个具备164期完整观测的六资产开发窗口，逐片核验SHA后派生规范化输入。这是软件集成验收范围；E01–E07原始实验规模、模型和统计结论由各自冻结注册表保持。

## 规范化输入

`qf.normalized-panel.v2` 是 JSON 对象。`normalize` 不覆盖已有文件，默认生成带 `TEAM_SYNTHETIC` 身份的可执行示例；`--input` 校验已有输入，`--frozen` 从归档派生。主要字段如下。

| 字段 | 形状/值 | 合同 |
|---|---|---|
| `schemaVersion` | `qf.normalized-panel.v2` | 固定版本 |
| `data_epoch` | 非空字符串 | 独立输入身份 |
| `asset_order` | 6个唯一字符串 | 所有数组共用资产轴 |
| `dates` | T个 `YYYY-MM-DD` | 严格递增，T至少146 |
| `return_unit` | `SIMPLE_FRACTION` | 0.01代表1%，收益大于−1 |
| `close_returns`、`open_returns` | T×6 | 有限数；分别截至当期收盘/开盘可见 |
| `labels` | T×6 | 第t行对应第t+2行开盘收益，即下一开盘至随后开盘 |
| `label_valid` | T×6布尔值 | 最后两期未观测标签必须为false |
| `label_available_dates` | T个日期或null | 不得早于真实退出开盘；未观测可null |
| `target` | `NEXT_OPEN_SIMPLE_RETURN` | 固定目标含义 |
| `features` | 可选T×6×6 | 六坐标有限数，调用方保证截至信号时点可见 |
| `parents` | JSON对象 | 来源路径/SHA或显式合成生成身份 |

省略 `features` 时由可见收盘收益构造当期收益、5/10/20/60期均值及20期波动。训练记录必须在首个评价信号之前已具备成熟标签；转换器和学习头仅拟合训练样本。

## 输出与不可覆盖规则

每次 `run` 写入 `output_dir/run_id`，已有目录直接拒绝。主要工件包括：`input.json`、`intent.json`、`mean_model.npz`、可选 `specific_risk_model.npz`、`risk_arrays.npz`、`risk_artifact.json`、`bridge_instance.json`、`qubo.json`、每条候选的 QCIS、`quantum_results.json`、`learning_proxy.json`、`candidate_request.json`、`selection.json`、`predictions.csv` 与 `result.json/result.sha256`。

五类观察工件保存实际计算现场：

- `feature_trace.npz`：`aggregated_features/train_mean/train_scale/angles/all_indices/train_indices/evaluation_indices`。
- `quantum_probabilities.npz`：`candidate_names/ideal/noisy`，完整链概率为6×64；专题另记录`noise_profiles`并按实际设置保存完整64态。
- `optimization_trace.json`：每候选的`evaluations`参数/目标序列、`nfev/status/message/termination`；固定模式优化求值数为0。
- `candidate_audit.csv`：六白名单特征、`observed_target/prediction/split/rank/selected`。
- `portfolio_solution.json`：实际经典位向量、穷举组合及收益/风险/费用分解。

结果对象统一记录 `experimentId/runId/dataEpoch/sourceCommit/workspaceCommit/executionMode/scientificStatus/archiveStatus/releaseStatus`、输入SHA、实现SHA、父工件与逐工件SHA。默认 `scientificStatus=LOCAL_VERIFIED`；本地示例与归档复算均不生成真实硬件结果身份。

旧 `run_topic()` 返回 `ResultBundle`，具有 `summary/tables/figures/output_dir`，`table(name)` 返回副本。其 `result.json` 保留 `qf.software-result.v1` 兼容结构，新完整方法链采用 `qf.software-result.v2`。两者均保留冻结输入及不可覆盖检查。

## 原命令兼容与实验复算

```bash
qf-algorithm demo --topic qaoa --data-root "$QF_DATA_ROOT" --output-dir outputs --run-id qaoa_001
qf-algorithm analyze --topic results --data-root "$QF_DATA_ROOT" --output-dir outputs --run-id review_001
qf-algorithm statistics --data-root "$QF_DATA_ROOT" --output-dir outputs/statistics_001
qf-algorithm recompute --experiment E01 --data-root "$QF_DATA_ROOT" --output-dir outputs --run-id e01_001
qf-algorithm recompute --experiment E05 --data-root "$QF_DATA_ROOT" --output-dir outputs --run-id e05_001 --stage prepare
qf-algorithm recompute --experiment E05 --data-root "$QF_DATA_ROOT" --output-dir outputs --run-id e05_001 --resume --job-id e05_B01_L0.1_p1_s1701
```

兼容专题为 `quickstart/data/risk/bridge/qaoa/qas/results`。`qf-reproduce` 与 `python software/qf_reproduce.py` 保持同一旧命令参数。`verify --full` 逐项核验覆盖清单，基础 `verify` 检查锁定数值依赖和7项注册结果SHA；JupyterLab为可选交互前端，Notebook执行依赖通过环境状态单独报告。

`statistics` 从E02预测表、E03日期误差数组、E04/E07持有区间损失和E05/E06冻结配对目标端点重新计算15项主比较，使用原2000次固定种子重采样和实验组内Holm校正，并逐项比对效应、置信区间和p值。E05/E06此命令复算的是已归档目标端点上的统计；从线路重新计算用 `recompute`。

`recompute` 为各E01–E07生成冻结任务计划，支持 `prepare/execute/summarize/all` 和 `--job-id`。完整E02/E03/E04/E05/E06/E07任务可消耗原实验量级计算资源；本次软件验收执行E01与一个E05冻结任务，核验全部实验的计划入口。任务内部失败进入停止态，使用新的runId调查恢复；`--resume` 只跳过SHA保持不变的完整任务边界。

## 学习代理与大模型受约束接口

```python
from qf_algorithm.selection import LearningProxy
model = LearningProxy().fit(feature_rows, observed_scores)
predicted = model.predict(candidate_feature_rows)
model.save("proxy.json")
restored = LearningProxy.load("proxy.json")
```

每个特征对象必须仅含原白名单：`localValidationLoss`、`quboObjectiveDegradation`、`compiledDepth`、`twoQubitGates`、`swapCount`、`calibrationNoiseProxy`。至少3个有限标签用于拟合；不得将未来硬件成绩加入预测特征。`select --input training.json --output candidate_request.json` 的训练文件含 `feature_rows/targets/candidate_ids/run_id/data_epoch`，可含 `training_count`。

`validate_decision(decision, request)` 要求原 `qf.qas30.ai-selection-decision.v2` 字段、固定阶段、预计算组合ID、完全一致的五候选顺序和原理由码白名单。原 TypeScript 接口及版本常量见 [contracts/qas30-ai-selector.ts](contracts/qas30-ai-selector.ts) 和 [contracts/qas30.ts](contracts/qas30.ts)。

生产适配入口 `GovernedLLMSelector(provider, model, invoke, envelope_verifier)` 为可注入可调用接口。`provider` 可为 `DEEPSEEK` 或 `MINIMAX`。`select()` 先用随包原 JSON Schema及有限集合不变量验证**生产** `qf.qas30.ai-selection-request.v2`，然后要求调用方控制面的 `AuthorizationEnvelope`/committing-dispatch验签函数校验当前租约、fence、动作及请求绑定。输入必须提供完整原生产候选/编译/校准/组合冻结证据；本地 `candidate_request.json` 是独立软件目录结构。

```python
from qf_algorithm.governance import GovernedLLMSelector
selector = GovernedLLMSelector(
    provider="DEEPSEEK", model=approved_model,
    invoke=governed_provider_invoke,
    envelope_verifier=control_plane_verify,
)
receipt = selector.select(
    frozen_production_request, data_epoch=frozen_epoch,
    authorization_envelope=committing_dispatch,
    resource_snapshot=fresh_green_snapshot,
    output_dir="governed_receipts",
)
```

`envelope_verifier` 必须返回经控制面验证的 `runId/dataEpoch/requestSha256/provider/model/actionId/attemptId`；`invoke` 接收请求和同一提交封套，返回 `decision/providerRequestId/usage`。接口按动作原子创建唯一尝试目录，fsync写入durable intent后单次调用；结果经约束检查、唯一providerRequestId占位和durable receipt落盘后可用。15秒资源门禁在真正调用前再次检查；未知、无ID、重复ID、不合格结果或回执落盘失败均保留粘滞停止态。生产控制面的验签/输运需由使用方注入，当前验收使用明确的离线fixture输运，未调用DeepSeek或MiniMax。

## 天衍176接口

`Tianyan176Adapter` 直接导出包内原 `qas30_experiment/qas30_tianyan` 的受治理方法：`require_authorization`、`require_resource_snapshot`、`validate_live_batch`、`login_once`、`submit_next`、`query_due`、`reconcile`、`validate_query_observation`。这组方法保留原每动作授权、冻结身份、durable intent、五线路唯一Query ID、计数位序、shots守恒、结果未知停止与查询/提交分离。生产HTTP输运为原单次请求实现；示例、Notebook和软件验收的执行范围为本地计算及归档复核。

本工作区冻结提交实现使用已通过target-native QCIS regularity核验且SHA绑定的线路，提交负载 `is_verify=False`，与本工作区配套合同测试一致。此字段不绕过本地线路/常规性冻结证据校验。

```bash
qf-algorithm audit-receipt --receipt query_observation.json --batch live_batch.json --submit-receipt submit_receipt.json
```

以上完整参数调用原回执对批次及提交回执复核。仅提供 `--receipt` 时只检查版本和文件SHA，结果明确为 `STRUCTURAL_INSPECTION_ONLY`。

## Notebook会话与已保存视图

八本Notebook按研究问题、运行准备、方法、完整核心实现、图表、配置探索、数值核对、来源八节展开，代码与结果默认可见。`notebooks`为源稿，`notebooks_executed`为保存全量默认输出的已执行稿。00/02/05/07调用完整链，02默认quantum_specific，07读取冻结窗口；01保存规范化冻结输入；03为Bridge；04为固定参数QAOA；06重算15主比较并读取配对测量归档。

`requirements-notebooks.lock`哈希锁定ipywidgets 8.1.9、jupyterlab_widgets 3.0.17和widgetsnbextension 4.0.16，与主依赖锁共同定义验收环境。

```python
from IPython.display import display
from qf_algorithm.notebook_runtime import NotebookSession
from qf_algorithm.notebook_audit import load_run, audit_run, compare_runs
session = NotebookSession("04", data_root=".", output_root="outputs/notebooks")
view = session.run_default()
display(session.controls())
display(session.comparison_controls())
changed = session.run({"risk_lambda": 10, "cost": 0.005, "shots": 128})
comparison = compare_runs(session.history[-2:])
```

`run_default()`同步计算；`run(config=None)`使用专题默认值合并显式对象，省略时使用控件待运行快照。`run_batch(configs)`接受1—3个配置并串行运行。`history`记录完成视图，`current`保留最近完整结果，`interactive_output`展示当前交互结果。控件按钮在工作线程运行，重复点击同一在途按钮共享已有任务。失败保留完成历史及绑定本次请求的错误记录。专题02的日期控件使用风险工件中的训练及评价日期，与已保存的风险读数逐一对应。

`RunView`公开`directory/result/documents/arrays/tables`与`run_id/configuration/summary`。每次请求保存完整UUID、有效配置、源模块SHA及数据根；结果含`notebook.request_sha256/wall_seconds`。renderer签名为`renderer(view, topic, selection=None)`，选择字段为date/asset/candidate。历史比较接受2—3份视图。

## 硬件与云配对归档读取

```python
from qf_algorithm.notebook_measurements import load_paired_measurements
measurement = load_paired_measurements(".")
hardware = measurement["hardware"]
cloud = measurement["cloud"]
print(hardware["available"], cloud["available"])
if hardware["available"]:
    print(hardware["records"], hardware["checks"], hardware["sources"])
print(measurement["paired_checks"])
```

返回hardware/cloud各自的`available/summary/records/checks/sources`；sources保存绝对路径、SHA、字节数和角色。当前归档为1,000条硬件与999条有效云记录，分别保留家族覆盖和原条件描述区间。加载器重查文件SHA、ID唯一性、分组点估计、距离关系及跨表配对。可选档案缺少时明确返回available=False；已存在而不一致时抛出校验错误。`acceptance_root=`可显式指定包含hardware_full/cloud_paired及output_manifest.json的验收根。

## 版本验收

2.1.0核心与Notebook运行层联合通过87项定向测试，测量加载器另通过4项，日期控件定向回归11项通过（其中2项新增）。普通路径及“中文 安装验收”路径分别安装同一构建快照，每处用Python及实际CLI运行默认和非默认配置，关键数值、选择、QCIS及计数记录一致。默认核心与原2.0.0验收结果逐项对应。

完整工作区的记录入口为`90_checks/competition_v4/core/README.md`。其中`installation_summary.json`绑定两处安装与wheel SHA，`parameter_kernel_regression.json`保存64态和角度效应回归，`paired_measurements_validation.json`保存423项读取核对。Notebook默认执行、显示图表和交付成员的最终验收记录随完整包提供。
