# 量融智枢已完成实验的本地复现说明

版本日期：2026年9月9日。本说明连接[实验设计](design.md)、[实验报告](report.md)与本地冻结数据、实现和数值复核。所有命令在WSL Ubuntu普通用户`yuxuan`下、工作区根目录执行。

## 1. 环境与本地归档

已完成E01—E07的输入、处理后面板、模型状态、路径、量子参数、实际编译QCIS、原始计数和终态回执均可从本工作区读取。287有1,000条有效线路；云终态索引覆盖1,000个原受理身份，其中999条具有完整有效计数，message为500条、QAOA为499条，有效shots为1,022,976。远端已关机并保留磁盘，本次复现从本地归档开始。

在原生WSL Bash执行：

```bash
cd /home/yuxuan/projects/Q-Fintelligence-Algorithm-Achievement
uname -a
whoami
pwd
git status --short --branch
bash 05_code/env/run-in-experiment-env.sh python -B -c 'import sys, numpy; print(sys.version); print(numpy.__version__)'
```

身份应为`yuxuan`，目录应为本工作区的WSL原生路径。包装器[run-in-experiment-env.sh](../../05_code/env/run-in-experiment-env.sh)加载项目已有环境并执行传入命令，以下Python命令均使用该入口。云分析的已记录运行环境为Python 3.11.15、NumPy 2.4.6。`-B`使验证以读取和数值运算为主，输入与完成结果保持原有字节。

[根README](../../README.md)提供当前材料入口；[主实验注册表](../../04_experiments/runs/e01_e07_remote_20260907T160709Z/experiment_registry.json)提供各组runId、dataEpoch与结果SHA；[归档接管入口](../../04_experiments/runs/remote_retirement_20260909/README.md)提供本地覆盖与原始资料映射；[处理后数据完整重建](../../04_experiments/runs/e01_e07_remote_20260907T160709Z/processed_rebuild/README.md)连接模型输入和保存状态。

## 2. 复现对象与检查层次

| 对象 | 本地入口 | 核验结果 |
|---|---|---|
| E01—E07主结果 | [scientific_facts.json](supporting/completion_20260909/scientific_facts.json) | 七组原JSON、源SHA、15主比较与次要数值 |
| 主比较独立审核 | [numeric_source_review.json](supporting/completion_20260909/numeric_source_review.json) | 源字节、提取对应及各组Holm值 |
| E02真实基准 | [e02_endpoint_review.json](supporting/completion_20260909/e02_endpoint_review.json) | 576日期、3,456资产日期、五种子MAE |
| 287完整1,000条 | [analysis.json](../../04_experiments/runs/hardware_matched_reference_20260908_v1/hardware_local_comparison/analysis.json) | 完整同线路分布及2,000次条件bootstrap |
| 287独立数值复核 | [hardware_local_review_v2.json](supporting/hardware_local_review_v2.json) | 1,000唯一Query ID、3,000父SHA、位序及区间 |
| 云999条有效配对 | [summary.json](supporting/completion_20260909/cloud_analysis/summary.json) | message 500、QAOA 499、有效shots 1,022,976 |
| 云父工件与终态 | [source_manifest.json](supporting/completion_20260909/cloud_analysis/source_manifest.json)、[终态审计表](supporting/completion_20260909/cloud_analysis/terminal_failures.csv) | 4,410父工件SHA、原受理及实际终态 |
| 云独立实现核验 | [independent_validation.json](supporting/completion_20260909/cloud_analysis/independent_validation.json) | 31,464逐线路指标及全部区间 |

字节核验确定当前输入与冻结输入的对应关系；数值核验确定源结果与统计提取关系；独立复算从计数和概率重建指标；图表阅读根据报告中的样本、轴和区间定义核对展示。各层检查输出自己的结论与对象，便于定位差异所在的计算环节。

## 3. 七组数值源与15项Holm值的只读核验

以下命令按数值事实索引逐文件检查SHA及字节数，并重新计算每个比较族的Holm值。它读取已保存的效应与bootstrap结果，复算多重性步骤；终点或完整区间的重算由后续对应数据入口完成。

```bash
bash 05_code/env/run-in-experiment-env.sh python -B - <<'PY'
import hashlib
import json
import math
from pathlib import Path

root = Path.cwd()
facts = json.loads((root / '01_docs/experiment_closeout_20260908/supporting/completion_20260909/scientific_facts.json').read_text())
count = 0
for group, item in facts['groups'].items():
    source = root / item['source']
    raw = source.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == item['source_sha256'], group
    assert len(raw) == item['source_bytes'], group
    saved = json.loads(raw)
    observed = item['observations']
    key = next((k for k in ('primary_comparisons', 'comparison_family', 'comparisons') if k in observed), None)
    if key is None:
        assert group == 'E01'
        continue
    rows = observed[key]
    assert rows == saved[key], (group, 'source extraction')
    order = sorted(range(len(rows)), key=lambda i: rows[i]['p_raw'])
    running = 0.0
    adjusted = [0.0] * len(rows)
    for rank, index in enumerate(order):
        running = max(running, (len(rows) - rank) * rows[index]['p_raw'])
        adjusted[index] = min(1.0, running)
    for row, value in zip(rows, adjusted):
        assert math.isclose(value, row['p_holm'], rel_tol=1e-12, abs_tol=1e-15)
        print(group, row['comparison'], row['effect'], row['ci95'], row['p_raw'], value)
    count += len(rows)
assert count == 15
print('PASS: 7 source SHA identities and 15 Holm-adjusted comparisons')
PY
```

主表的比较族大小依次为E02两项、E03四项、E04三项、E05两项、E06两项、E07两项。效应均按方法减参照读取。固定与选中相同的两项零效应应保持0、[0,0]、p=1。比较族的范围是复核对象的一部分，E04和E07共享端点时仍分别计算族内校正。

## 4. E02绝对MAE与同一前端核验

以下代码从最终预测CSV重新按资产、日期、训练种子汇总MAE，同时核对该表SHA。每日期必须有六条资产记录，总体576日期、3,456记录；每种子使用相同观测标签。

```bash
bash 05_code/env/run-in-experiment-env.sh python -B - <<'PY'
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

root = Path.cwd()
base = root / '04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/results/E02_mapping_v1'
result = json.loads((base / 'result.json').read_text())
source = base / 'predictions.csv'
assert hashlib.sha256(source.read_bytes()).hexdigest() == result['predictions_sha256']
with source.open(encoding='utf-8', newline='') as handle:
    rows = list(csv.DictReader(handle))
by_date = defaultdict(list)
for row in rows:
    by_date[row['date']].append(row)
assert len(rows) == 3456 and len(by_date) == 576
assert all(len(items) == 6 and len({r['asset'] for r in items}) == 6 for items in by_date.values())
mae = {}
for arm in ('selected', 'fixed', 'classical'):
    seeds = []
    for seed in range(1701, 1706):
        dates = []
        for date in sorted(by_date):
            errors = [abs(float(r[f'{arm}_seed{seed}']) - float(r['future5_downside_annualized_original_scale'])) for r in by_date[date]]
            dates.append(math.fsum(errors) / 6)
        seeds.append(math.fsum(dates) / len(dates))
    mae[arm] = math.fsum(seeds) / len(seeds)
assert mae['selected'] == mae['fixed']
reference = next(r for r in result['comparison_family'] if r['comparison'] == 'selected_vs_classical')
assert math.isclose(mae['selected'] - mae['classical'], reference['effect'], abs_tol=1e-15)
print(json.dumps({'state': 'PASS', 'mae': mae, 'dates': len(by_date), 'asset_dates': len(rows)}, ensure_ascii=False))
PY
```

输出MAE应约为选中与固定0.05218022770281881、经典0.05276326579603911，差为−0.0005830380932203005。[E02独立端点审核](supporting/completion_20260909/e02_endpoint_review.json)保存这一汇总的独立结果。Gram最小特征值、PSD修正范数和两个同SHA缓存见该组result.json；其科学解释按单层map_00的实际门序和核公式读取。

## 5. 云999条配对与全部区间的完整只读复算

已完成目录的正式复算入口为[reproduce.py](supporting/completion_20260909/cloud_analysis/reproduce.py)。该脚本无命令行参数，读取同目录分析实现、源清单、summary、CSV和独立验证记录：

```bash
bash 05_code/env/run-in-experiment-env.sh python -B \
  01_docs/experiment_closeout_20260908/supporting/completion_20260909/cloud_analysis/reproduce.py
```

验收输出包含`state: PASS`、`parent_files_verified: 4410`、`paired_circuits_recomputed: 999`、`family_metrics_and_bootstrap_exactly_reproduced: true`、`source_and_result_writes: 0`和`external_calls: 0`。该入口已完成实际离线运行。它从原始计数与概率重建逐线路指标，再按冻结种子重新生成全部family区间，并逐字段比较保存CSV和summary。

复算必须保留两个family的真实分母。message为500条、100个五条块，QAOA为499条、99个五条块及一个四条块。每次抽100原块时，四条块贡献四条有效记录，均值分母为该次抽中有效条数；所有指标共用抽样索引。计数q0…q5字符串经翻转成为q0最低有效位的整数索引。TV用绝对差和的一半，H²用平方根概率差平方和的一半，H取其平方根。

[独立验证实现](supporting/completion_20260909/cloud_analysis/verify_independently_v2.py)使用标量math.fsum与batch次数矩阵，已重算31,464指标，逐线路最大差2.22×10⁻¹⁶，区间最大差5.56×10⁻¹⁶。其口径和实现SHA见[validation_plan_v2.json](supporting/completion_20260909/cloud_analysis/validation_plan_v2.json)。复算资源记录为用户CPU1.13秒、系统CPU0.60秒、墙钟2.51秒、峰值RSS158,892KiB，见[resource_observation.json](supporting/completion_20260909/cloud_analysis/resource_observation.json)。

云工件完整性可继续按封存清单检查：

```bash
bash 05_code/env/run-in-experiment-env.sh python -B - <<'PY'
import hashlib
import json
from pathlib import Path
base = Path('01_docs/experiment_closeout_20260908/supporting/completion_20260909/cloud_analysis')
manifest = json.loads((base / 'artifact_manifest.json').read_text())
for entry in manifest['files']:
    data = (base / entry['path']).read_bytes()
    assert len(data) == entry['bytes'], entry['path']
    assert hashlib.sha256(data).hexdigest() == entry['sha256'], entry['path']
print('PASS:', len(manifest['files']), 'cloud analysis artifact identities')
PY
```

## 6. 在新目录重算287完整1,000条硬件分析

完整硬件集的现行离线入口为[hardware_matched_analysis.py](../../05_code/experiments/remote_20260908/hardware_matched_analysis.py)，其必要参数为`--run`和`--output`。这里`--run`指向既有同线路参照根，`--output`指向新派生目录；输入总体为完整1,000条硬件与本地参照。该现行入口已实际运行，1,000条逐线路记录及全部family均值、区间与原结果精确一致，墙钟2.59秒；[本次复算回执](supporting/completion_20260909/hardware_reproduction/review.json)和[派生身份](supporting/completion_20260909/hardware_reproduction/plan.json)保存核验结果。云999条有效集使用上一节入口及其冻结分析口径。

在同一个Bash会话执行以下连续步骤。先创建唯一的新运行目录并冻结派生身份，再运行分析，最后比较原始family结果。新运行的输入指向既有证据，输出有自己的runId、dataEpoch和SHA清单。

```bash
set -euo pipefail
task_repro_run="hardware_readback_$(date -u +%Y%m%dT%H%M%SZ)"
task_repro_output="04_experiments/runs/${task_repro_run}"
export task_repro_run task_repro_output
mkdir -- "$task_repro_output"
bash 05_code/env/run-in-experiment-env.sh python -B - <<'PY'
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

root = Path.cwd()
out = root / os.environ['task_repro_output']
paths = [
    '05_code/experiments/remote_20260908/hardware_matched_analysis.py',
    '04_experiments/runs/hardware_matched_reference_20260908_v1/analysis_plan.json',
    '04_experiments/runs/hardware_matched_reference_20260908_v1/local_reference/manifest.json',
    '04_experiments/runs/hardware_matched_reference_20260908_v1/local_reference/summary.json',
    '04_experiments/runs/hardware_matched_reference_20260908_v1/hardware_local_comparison/analysis.json',
]
identity = {
    'run_id': os.environ['task_repro_run'],
    'data_epoch': os.environ['task_repro_run'] + '-v1',
    'experiment_id': 'E07',
    'source_commit': 'cd6e11f8d587567da6a99741d22bba3b42d7d330',
    'workspace_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
    'created_at': datetime.now(timezone.utc).isoformat(),
    'execution_mode': 'OFFLINE_LOCAL_DERIVED_RECOMPUTATION',
    'scientific_status': 'LOCAL_VERIFICATION_PENDING',
    'archive_status': 'NEW_DERIVED_DIRECTORY',
    'release_status': 'NOT_RELEASED',
    'parents': [{'path': p, 'sha256': hashlib.sha256((root / p).read_bytes()).hexdigest()} for p in paths],
}
with (out / 'derivation_identity.json').open('x', encoding='utf-8') as handle:
    json.dump(identity, handle, ensure_ascii=False, indent=2)
    handle.write('\n')
PY
bash 05_code/env/run-in-experiment-env.sh python -B \
  05_code/experiments/remote_20260908/hardware_matched_analysis.py \
  --run 04_experiments/runs/hardware_matched_reference_20260908_v1 \
  --output "$task_repro_output"
bash 05_code/env/run-in-experiment-env.sh python -B - <<'PY'
import hashlib
import json
import os
from pathlib import Path

out = Path(os.environ['task_repro_output'])
original = Path('04_experiments/runs/hardware_matched_reference_20260908_v1/hardware_local_comparison/analysis.json')
a = json.loads(original.read_text())
b = json.loads((out / 'analysis.json').read_text())
assert b['circuit_count'] == 1000
assert b['hardware_shots'] == b['local_finite_shots'] == 1024000
assert b['observed_calibration_snapshots'] == 1
assert a['family_results'] == b['family_results']
assert a['records'] == b['records']
verification = {
    'run_id': os.environ['task_repro_run'],
    'state': 'PASS',
    'scientific_status': 'LOCAL_VERIFIED',
    'circuit_count': 1000,
    'family_results_and_records_exact_match': True,
    'external_calls': 0,
    'artifacts': [{'path': p.name, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(out.iterdir()) if p.is_file()],
}
with (out / 'verification.json').open('x', encoding='utf-8') as handle:
    json.dump(verification, handle, ensure_ascii=False, indent=2)
    handle.write('\n')
print(json.dumps(verification, ensure_ascii=False))
PY
```

分析JSON沿用输入参照运行名作为其`run_id`字段，新生成动作的运行身份保存于同目录`derivation_identity.json`，最终核验保存于`verification.json`。比较对象为完整逐线路数值和family区间；生成时间与所用实现SHA由新工件记录。若某次复算目录已经存在，选择新的运行名继续形成新的派生记录。

## 7. E01—E07进一步重建的实现与冻结入口

完整模型重建从[处理后数据重建入口](../../04_experiments/runs/e01_e07_remote_20260907T160709Z/processed_rebuild/README.md)读取保存面板、模型状态、配置与依赖清单。下面列出每层核验所需的真实实现和关键冻结参数，便于将数值差定位到数据、前端、训练头或执行账。

| 实验 | 实现入口 | 需保持的冻结条件 |
|---|---|---|
| E01 | [bridge.py](../../05_code/experiments/remote_20260908/bridge.py) | 60合成案例、对称矩阵双计数、常数、占用数与风险扰动 |
| E02 | [run_e02.py](../../05_code/experiments/remote_20260908/run_e02.py)、[quantum_features.py](../../05_code/experiments/remote_20260908/quantum_features.py) | 三折训练键、32锚点、map_00、五种子、主块长80 |
| E03 | [股票冻结](../../04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/stock_v1/freeze.json) | 月度可见活动轴、24缓存、725日期行与240/485划分 |
| E04/E07 | [finance_v1冻结](../../04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/finance_v1/freeze.json)、[E04结果](../../04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/finance_actions_v2/report_E04.json)、[E07结果](../../04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/finance_actions_v2/report_E07.json) | 公司行动v2身份、既有预测/风险头SHA、λ=10、k=5、五成本与连续账本 |
| E05/E06 | [quantum_search.py](../../05_code/experiments/remote_20260908/quantum_search.py)、[quantum_freeze.json](../../04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/quantum_freeze.json) | 20可行态、27目标、100评价预算、冻结边序、噪声与种子 |
| E05/E06汇总 | [e05_summary.json](../../04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/e05_summary.json)、[e06_summary.json](../../04_experiments/runs/e01_e07_remote_20260907T160709Z/remote_results/e06_summary.json) | `paired_units`中的27目标/8基础问题及每单元父SHA |

E03先在同日期共同资产内重算MAE、MSE和RMSE，再沿冻结种子汇总。E04/E07从每种子完整485期净收益计算CVaR，尾部等效质量24.25，首次入场费用及后续开盘费用沿原执行账归属。E05以每目标五种子平均，再按27目标重采样，并保留九基础日期簇敏感性。E06先在每基础问题内平均候选、种子和四噪声档，再对八问题重采样。每一种统计对象在相同冻结输入上比较，使方法和参照保持配对。

如生成新的模型或统计结果，为新动作建立独立runId、dataEpoch和输出目录，并在计算前记录输入、参数及实现SHA。原始行情、清洗表、保存模型与已完成结果各自保持原字节，新工件登记父SHA和变换说明。任何差异首先按字节身份、时间划分、计数守恒和统计聚合顺序定位，再记录实际数值变化。

## 8. 目录、冻结数据与交付核验

工作区已有检查入口如下，适合在完成上述针对性复算后串行执行：

```bash
bash 05_code/env/run-in-experiment-env.sh python -B \
  05_code/checks/validate_research_revision.py
npm run data:check
npm run validate
git diff --check
```

冻结数据检查核对登记输入与SHA，目录检查核对布局与治理关系，Markdown检查包括三份正文所有相对文件链接。报告三幅图分别使用硬件完整1,000条与云有效999条总体，复核时按图注读取轴、参照及条件区间。对应PNG、逐线路CSV和summary均有清单身份。

本次已完成复核可从[数值来源审核](supporting/completion_20260909/numeric_source_review.json)、[E02端点审核](supporting/completion_20260909/e02_endpoint_review.json)、[硬件独立复核](supporting/hardware_local_review_v2.json)、[云独立验证](supporting/completion_20260909/cloud_analysis/independent_validation.json)和[云配对审阅](supporting/completion_20260909/analysis_review.json)逐项读取。运行者保留实际命令、环境版本、退出状态、输出SHA和差异检查结果，即可把本地复算连接到完整实验设计与报告。
