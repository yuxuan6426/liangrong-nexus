"""Build eight expanded notebooks from executable research sections."""
from pathlib import Path
import argparse, base64, json
import nbformat as nbf

ROOT=Path(__file__).resolve().parents[1]
TOPICS=[
 ('00_quickstart','风险增强组合决策：从行情到计算结果','n00_method_overview','使用可复现合成行情，观察量子特征、收益学习、风险建模、组合求解和线路选择如何衔接。结果用于理解阶段之间的计算关系。'),
 ('01_data_preparation','金融数据：资产轴、决策时间与目标收益','n01_decision_clock','从冻结行情派生六资产窗口，逐项查看简单收益、标签成熟日期和数组轴。结果用于准备在决策时点可见的模型输入。'),
 ('02_risk_learning','量子读出、收益学习与特定风险估计','n02_quantum_risk','在可复现行情上展开量子编码、十一维读出、收益梯度学习和特定风险估计。保存模型的预测复算连接训练结果与风险使用。'),
 ('03_bridge_portfolio','组合目标：收益、风险、费用与数学转换','n03_portfolio_bridge','使用冻结六资产实例，展开64个二元状态与20个可行组合，逐项连接原目标、QUBO和Ising表示，解释经典参照持仓。'),
 ('04_qaoa','固定持仓数QAOA：从目标到测量分布','n04_qaoa_structure','使用冻结组合实例和实际QCIS，观察角度、概率、采样频率与目标值。线路资源、位序和shots核对共同说明测量结果的含义。'),
 ('05_qas_noise','候选线路评价与学习代理选择','n05_proxy_selection','在同一组合目标下评价六条候选线路，以四条训练候选拟合代理，以两条留出候选观察预测，形成五候选选择集合。'),
 ('06_experiment_analysis','冻结实验：统计复算与测量档案','n06_statistical_audit','按原实验配置复算十五项主比较，逐项连接效应、置信区间、校正p值与来源；读取已有硬件和云端的配对观测。'),
 ('07_frozen_method_chain','冻结行情上的风险建模与线路选择','n07_frozen_chain','从冻结行情的六资产窗口贯通特征、预测、协方差、组合目标、候选线路与代理排序。阶段产物和来源关系支持完整计算复核。'),
]

def build(figures):
    from qf_algorithm.notebook_display import METHODS
    outputs=[]
    for name,title,figure,intro in TOPICS:
        topic=name[:2];cells=[]
        def md(value):cells.append(nbf.v4.new_markdown_cell(value))
        def code(value):cells.append(nbf.v4.new_code_cell(value))
        md('# '+title+'\n\n软件版本 **2.1.0**。'+intro+'\n\n本页按研究问题、运行配置、计算步骤、核心实现、图表解释、参数探索、数值核对和来源记录展开。打开已执行稿可阅读默认结果；连接Python内核后可逐格执行或从头运行全部单元。')
        md('## 1 研究问题与结果概览\n\n'+intro+'\n\n结构图呈现本页的计算关系；各项数值、线路参数和资源数量由下方实际运行产生。')
        path=figures/(figure+'.png')
        if not path.is_file():raise FileNotFoundError(path)
        cell=nbf.v4.new_markdown_cell('!['+title+'](attachment:'+figure+'.png)\n\n图：'+title+'。中文宋体，西文及数字Times New Roman。')
        cell['attachments']={figure+'.png':{'image/png':base64.b64encode(path.read_bytes()).decode()}}
        cells.append(cell)
        code('''from pathlib import Path
import os
from IPython.display import display, Markdown
from qf_algorithm import __version__
from qf_algorithm.notebook_runtime import NotebookSession
from qf_algorithm.notebook_display import (show_overview, show_methods, show_sources,
    show_figures, show_audit, show_provenance, table, render_run)
from qf_algorithm.notebook_audit import compare_runs
session = NotebookSession(topic="'''+topic+'''", data_root=os.environ.get("QF_DATA_ROOT"),
    output_root=os.environ.get("QF_OUTPUT_ROOT", "outputs/notebooks"),
    renderer=lambda *args, **kwargs: None)
view = session.run_default()
session.renderer = render_run
print("qf-algorithm", __version__)
show_overview(view, session.topic)''')
        md('## 2 运行准备与参数\n\n控件显示本页适用的参数。成本以基点输入，10基点等于比例0.001；γ和β的单位为弧度。调整控件后，状态显示待运行配置。点击运行按钮会冻结这次参数并生成独立运行标识。\n\n日期、资产及候选下拉框浏览当前已完成记录，图表与来源随对象同步。当前有效配置以上方结果记录为准。')
        code('display(session.controls())')
        md('## 3 方法与计算步骤\n\n本节从计算关系展开公式与实际中间量。')
        code('show_methods(view, session.topic)')
        if topic in {'00','02','07'}:
            md('### 特征编码与模型产物\n\n训练期均值和尺度定义标准化变换，编码角度及可测读出保存为数值数组。以下代码直接读取本次记录的数组，显示单个日期的完整特征向量。')
            code('''trace = view.arrays["feature_trace"]
for key in ("train_mean", "train_scale"):
    table([{"字段": key, "完整数值": trace[key].tolist()}])
for key in ("aggregated_features", "angles"):
    table([{"字段": key, "数组形状": str(trace[key].shape), "首个日期的完整数值": trace[key][0].tolist()}])
table([{"对象": "首个日期量子读出", "完整数值": view.arrays["risk_arrays"]["readout"][0].tolist()}])''')
        if topic=='06':
            md('### 既有硬件与云端配对记录\n\n下面按照Query ID与线路身份展开已归档测量记录，列出统计对象、来源文件和逐项核对结果。每个设备家族的比较条件随原记录呈现。')
            code('''from qf_algorithm.notebook_measurements import load_paired_measurements
measurement = load_paired_measurements(session.data_root)
for family in ("hardware", "cloud"):
    item = measurement[family]
    display(Markdown("### "+{"hardware":"硬件测量", "cloud":"云端参照"}[family]))
    if item["available"]:
        table([{"统计字段": k, "记录": str(v)} for k,v in item["summary"].items()])
        table(item["records"], "配对记录")
        table(item["checks"], "测量与统计核对")
        table(item["sources"], "来源文件及SHA256")
    else:
        display(Markdown(item.get("reason", str(item))))
table(measurement["paired_checks"], "跨记录配对核对")''')
        md('## 4 相关核心实现\n\n以下内容递归展开当前安装包的完整相关函数、类及计算常量，标明文件路径、起始行与文件SHA256。点击源码链接可打开随页保存的原样快照，并以父路径和SHA核对来源。函数的输入、计算步骤和输出可以与本次工件逐项对应。第三方数值计算由所列Python接口调用，其版本随运行环境记录。')
        code('show_sources(session.topic)')
        md('## 5 图表与结果解释\n\n每幅数据图使用本次运行保存的数组或表格。图题指出计算对象，图注说明时间、单位或比较条件；同目录保存600 dpi PNG、矢量SVG与来源记录。')
        code('show_figures(view, session.topic)')
        md('## 6 参数探索与配置比较\n\n先选择风险权重或交易成本预设轴，也可以填写最多三份完整有效配置，再显式启动串行计算。完成后从历史记录选择两至三次，比较变化参数、共同条件、实际结果与耗时。\n\n单次运行及每组比较都有独立配置快照和输出目录。上方默认实例与下方新运行的身份分别列明；页面保留已完成结果供继续阅读。')
        code('display(session.comparison_controls())')
        md('## 7 数值核对\n\n逐项列出计算对象、预期关系、实测值、最大误差及容差。来源SHA检查对应实际文件；数学核对使用保存的中间数组独立复算。')
        code('checks = show_audit(view)\nassert (checks["结果"] == "通过").all(), "请根据数值核对表定位需要复核的对象"')
        md('## 8 计算记录与来源\n\n输入、模型、实现、配置和输出共同确定本次计算。点击源码、工件与图源链接可打开随页保存的原样快照；随页清单列出父路径、父SHA与快照SHA。离线文件位于同级notebook_assets目录，完整归档的其他工件可通过交付成员清单定位。')
        code('show_provenance(view)')
        doc=nbf.v4.new_notebook(cells=cells,metadata={'kernelspec':{'name':'python3','language':'python','display_name':'Python 3.11 (qf-algorithm 2.1.0)'},'language_info':{'name':'python','version':'3.11'},'qf':{'version':'2.1.0','topic':topic,'structure_figure':figure,'default_expanded':True}})
        for index,cell in enumerate(doc.cells):
            cell.id=f'{topic}-{index:02d}'
            if cell.cell_type=='code':cell.metadata.update({'jupyter':{'source_hidden':False,'outputs_hidden':False}})
        destination=ROOT/'notebooks'/(name+'.ipynb');destination.parent.mkdir(exist_ok=True)
        nbf.write(doc,destination);outputs.append({'path':str(destination),'cells':len(cells)})
    return outputs

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--figures',type=Path,default=ROOT/'figures')
    print(json.dumps(build(parser.parse_args().figures),ensure_ascii=False,indent=2))
