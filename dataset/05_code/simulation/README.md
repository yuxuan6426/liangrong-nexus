# 本地含噪 QCIS 链路

普通仿真、云端含噪 SDK、账户使用、查询回执与复用步骤统一见[仿真机与含噪仿真机调用指南](simulator_call_guide.md)。已成功的云端调用见[SDK 验收报告](../../04_experiments/runs/swn_sdk_once_20260906T132623Z/report.md)。

在项目现有 Python 环境中运行，不需要新增软件包。实现入口为 [local_noise.py](local_noise.py)，文件接口为 [local_sim_run.py](local_sim_run.py)，批量运行与复核分别见 [run_noise_pilot.py](run_noise_pilot.py)、[validate_noise_pilot.py](validate_noise_pilot.py)。

已完成的 [38 条线路试跑](../../04_experiments/runs/noise_sim_reproduction_20260906T124300Z/report.md)包含精确概率、采样计数和可直接分析的 CSV。cqlib 1.3.11 用于 QCIS 与理想概率对照；密度矩阵噪声由本工作区代码显式实现。

## 文件链路

在新的活动运行目录中准备 `data.qcis` 和 `config.json`，然后执行：

```bash
bash 05_code/env/run-in-experiment-env.sh python -B \
  05_code/simulation/local_sim_run.py \
  04_experiments/runs/NEW_RUN/LOCAL_CASE
```

目录需位于 `04_experiments/runs/` 内；输出为 `result/run.json` 和 `result/data.json`。结果目录已存在时拒绝覆盖。可参考已验收的 [Bell 示例配置](../../04_experiments/runs/noise_sim_reproduction_20260906T124300Z/file_chain_demo/config.json)与[线路](../../04_experiments/runs/noise_sim_reproduction_20260906T124300Z/file_chain_demo/data.qcis)。

```json
{
  "schemaVersion": "qf.local-noise-config.v1",
  "shots": 1024,
  "seed": 20260906,
  "rules": [
    {"channel": "bit_flip", "p": 0.1, "qubits": [1], "gates": ["CX"], "position": "after_gate"}
  ]
}
```

当前本地配置是版本化的自定义合同。云端 `noise`／`rules` 需要经过参数语义对齐，不能直接当作这里的配置使用。

## 数学与位序合同

- `bit_flip`、`phase_flip`、`bit_phase_flip`：分别以概率 p 施加 X、Z、Y，其余概率施加 I。
- `pauli`：显式 `params.px/py/pz`，I 的概率为剩余值；三者之和不得超过 1。
- `depolarizing`：单比特通道 `(1-p)ρ + p I/2`；对纠缠子系统按局部完全混合通道计算。p 不是三种非单位 Pauli 错误的总概率。
- `amplitude_damping`：K0=diag(1,sqrt(1-p))，K1 的 (0,1) 元素为 sqrt(p)。
- `phase_damping`：K0=diag(1,sqrt(1-p))，K1=diag(0,sqrt(p))；相干项乘 sqrt(1-p)。
- `readout`：测量后的经典混淆，支持独立 `params.p01/p10`，或行表示真实状态、列表示观测状态的 `params.matrix`。量子密度矩阵保留读出噪声前的状态。

上述通道定义与 [Qiskit Aer 噪声函数文档](https://qiskit.github.io/qiskit-aer/apidocs/aer_noise.html)中的常见模型相联系；本次未安装或调用 Aer。云端阻尼的三个参数和通道组合次序尚未通过云端结果对齐。

QCIS 比特按首次出现建立映射，第一个内部比特是最低位。输出标签按终端 M 的出现顺序反转，`bitOrderMSBFirst` 明示每位对应哪个 Q 编号。稀疏编号、逆序和部分测量均有独立测试。

量子噪声在命中门后，按规则顺序逐条施加于该门参与且被选中的比特；双比特门的两端分别施加独立单比特通道。它不等于任意相关双比特噪声。读出通道统一在末端处理。

支持 I/H/X/Y/Z/S/S+/T/T+/RX/RY/RZ/CX/CZ/SWAP 与终端 M；不支持中途测量、条件反馈、泄漏、串扰、自动微分和以门时长计算的 T1/T2 噪声。角度必须为有限数字。I 在本地表示恒等酉算符，SDK 理想对照把无时长的 I 补为零时长。

引擎限制 10 比特，首批最多 6 比特。稠密 complex128 密度矩阵在 16 比特时单个矩阵即需 64 GiB，不能把平台显示的 16 比特直接照搬到本地或当前远端内存预算。

## 复核与扩展

```bash
bash 05_code/env/run-in-experiment-env.sh python -B -m unittest discover \
  -s 05_code/checks/tests -p test_local_noise_simulator_20260906.py -v
```

批量运行要求先建立新的 `run_identity.json`，再依次执行 `run_noise_pilot.py prepare --run ...` 与 `execute --run ...`。输入冻结后实施 SHA 校验；已有结果不覆盖。`summarize_noise_pilot.py RUN` 将结果投影为 CSV；已存在的分析目录也不覆盖。

本链路适用于固定线路的噪声鲁棒性和采样预算实验。新日期上的预测／决策结论应使用另行冻结的 G01—G07 方法合同和数据输入。相同概率上的不同随机种子属于数值采样重复。
