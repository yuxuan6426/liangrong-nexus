# 量融智枢算法软件 2.1.0

软件提供风险增强组合优化的Python包、统一CLI和八本Notebook。风险系数、交易成本和QAOA角度贯通目标、线路和评价；完整链保存特征编码、概率、优化轨迹、候选审计及组合目标分解。

在完整交付根目录安装，软件目录为`software`；本工作区的软件目录为`05_code/software_delivery/v4/software`。

```bash
if [ -f "$PWD/software/pyproject.toml" ]; then
  export QF_SOFTWARE_ROOT="$PWD/software"
else
  export QF_SOFTWARE_ROOT="$PWD/05_code/software_delivery/v4/software"
fi
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r "$QF_SOFTWARE_ROOT/requirements.lock"
python -m pip install --require-hashes --no-deps -r "$QF_SOFTWARE_ROOT/requirements-notebooks.lock"
python -m pip install --no-deps --no-build-isolation "$QF_SOFTWARE_ROOT[notebooks]"
export QF_DATA_ROOT="$PWD"
export QF_OUTPUT_ROOT="$PWD/outputs"
qf-algorithm --version
qf-algorithm verify --data-root "$QF_DATA_ROOT"
qf-algorithm run --output-dir "$QF_OUTPUT_ROOT" --run-id first_run \
  --shots 128 --epochs 4 --risk-lambda 1 --cost 0.001 \
  --qaoa-gamma 0.6 --qaoa-beta 0.25 --qaoa-mode optimize
```

成功结果位于`outputs/first_run`，包含`result.json`、`result.sha256`和逐工件清单。完整链默认六资产、三持仓、λ=1、成本0.001、40训练轮次、1024 shots及18次以内COBYLA求值。专题04继承冻结实例λ=0.1，默认固定角度[0.6,0.25]。

八本Notebook按研究问题、运行配置、方法、完整核心实现、图表、参数比较、数值核对和来源八节展开。`notebooks`保存源稿，`notebooks_executed`保存全量默认输出。连接内核后可以更改适用参数、串行比较最多三组配置，以及选择2—3次完成历史。

```bash
export QF_NOTEBOOK_ROOT="$QF_OUTPUT_ROOT/notebooks_session_001"
export QF_NOTEBOOK_ASSET_ROOT="$QF_OUTPUT_ROOT/notebook_assets"
mkdir -p "$QF_OUTPUT_ROOT"
mkdir "$QF_NOTEBOOK_ROOT"
mkdir -p "$QF_NOTEBOOK_ASSET_ROOT"
if [ -d "$QF_SOFTWARE_ROOT/notebook_assets" ]; then
  cp -R -n "$QF_SOFTWARE_ROOT/notebook_assets/." "$QF_NOTEBOOK_ASSET_ROOT/"
fi
if [ -d "$QF_SOFTWARE_ROOT/notebooks_executed" ]; then
  cp "$QF_SOFTWARE_ROOT/notebooks_executed/"*.ipynb "$QF_NOTEBOOK_ROOT/"
else
  cp "$QF_SOFTWARE_ROOT/notebooks/"*.ipynb "$QF_NOTEBOOK_ROOT/"
fi
python -m ipykernel install --user \
  --name qf_algorithm_210 --display-name "QF Algorithm 2.1.0"
python -m jupyterlab --ServerApp.root_dir="$QF_OUTPUT_ROOT"
```

在JupyterLab文件浏览器中打开`notebooks_session_001`，再选择所需Notebook副本和`QF Algorithm 2.1.0`内核。源码、工件和图源链接打开同级`notebook_assets`中的随页快照；来源清单保留父路径与SHA。再次建立工作副本时使用新的目录名。

```python
from IPython.display import display
from qf_algorithm.notebook_runtime import NotebookSession
session = NotebookSession('04', data_root='.', output_root='outputs/notebooks')
view = session.run_default()
display(session.controls())
display(session.comparison_controls())
```

完整操作与参数参考见[INTERFACES.md](INTERFACES.md)，来源关系见[provenance/imports.json](provenance/imports.json)，锁定依赖见[requirements.lock](requirements.lock)及[requirements-notebooks.lock](requirements-notebooks.lock)。数据根、安装目录和用户输出目录分别设置；每次完成计算保留自己的身份、配置和SHA。
