<div align="center">

<img src="website/public/art/readme-banner.png" alt="量融智枢 · LiangRong Nexus" width="100%" />

# 量融智枢 · LiangRong Nexus

**面向真实金融风控与投研的量子-经典混合组合优化引擎、天衍-287 真机回执审计库与 Web/桌面双端一致多智能体工作台**

简体中文 | [English](README.en.md) · [在线产品页](https://yuxuan6426.github.io/liangrong-nexus/) · [Windows 安装包 (v2.1.0)](https://github.com/yuxuan6426/liangrong-nexus/releases/tag/v2.1.0) · [AGPL-3.0 协议](LICENSE)

</div>

---

## 为什么做「量融智枢」

在真实的金融组合优化与量子计算研究中，研究者往往在三处卡壳：**算法论文代码无法在普通电脑上离线复现、真实超导量子硬件的噪声与经典求解缺少可审计对照、以及多智能体工作台在 Web 端与桌面客户端之间能力割裂**。

**量融智枢（LiangRong Nexus）** 将四层能力整合进同一个可复现开源仓库：

- **零 Token 确定性计算内核（`engine/qf_algorithm/` + `dataset/`）**：普通 CPU 在 15 秒内即可完成 8 道全链路复现门禁，覆盖行情清洗、Ledoit-Wolf 收缩协方差与稀疏风险图、QUBO-Ising 精确代数桥接（能量差 $< 10^{-11}$）、QAOA/QAS 变分线路编译与天衍-287 超导真机 1,000 线路（1,024,000 shots）配对回执统计审计。
- **Web 端与 Windows 桌面端 100% 一致体验（`app/` + `teams/`）**：通过内置受限 stdio MCP 桥接层（`app/server/qf-workspace-mcp.ts`）彻底解耦 Electron 桌面 GUI 依赖，无论双击 `启动量融智枢Web版.cmd` 还是安装 `QF-Bot-0.1.184-setup.exe`，四位领域智能体均具备同等的工作区读写、技能调用与安全围栏保护。
- **原生零依赖国产大模型与数据源直连**：内置本地路由 + 12 家国内主流官方大模型接入矩阵（支持实时拉取模型 ID 与一键全局切换），以及零 Python 依赖的**中国电信天衍量子计算云平台（`qc.zdxlz.com`）**与 **Tushare Pro（支持自定义网关）**原生客户端，支持设置页一键连通验真与对话只读直连。
- **展开式专业量化工具链 UI**：运行期间自动展开「量子金融工具链执行流」逐条展示领域环节名、等宽参数胶囊与实时耗时，回复完成后自动收起为单行摘要条，随时点击展开查看每步回执。

<div align="center">
<img src="website/public/art/workflow-pipeline.svg" alt="量融智枢全链路架构" width="100%" />
</div>

---

## 核心能力一览

- **多资产行情面板与风险图估计** · `skills/qf-data-panel-curator` · `skills/qf-risk-graph-estimator`
  支持 Tushare Pro 实时拉取 A 股/指数日线并一键落盘为对齐收益率面板 CSV，构建 Ledoit-Wolf 解析收缩协方差与稀疏相关性风险图。
- **QUBO-Ising 精确映射与自适应 QAOA/QAS 编译** · `skills/qf-qubo-ising-bridge` · `skills/qf-qaoa-qas-compiler`
  将离散投资组合优化严格转化为 Ising 哈密顿量，校验精确基态能量，并导出兼容天衍超导芯片拓扑的 CQASM/OpenQASM 线路与资源深度统计。
- **天衍-287 真机回执统计审计与零 Token 复现** · `skills/qf-hardware-receipt-auditor` · `skills/qf-experiment-reproducer`
  客观复核 1,000 条天衍-287 真机线路（1,024,000 shots）与 999 条云端配对线路（1,022,976 shots）的 TV 误差、可行解率与 Holm-Bonferroni 校正显著性。
- **四角色量子金融多智能体协作团队** · `teams/qf-workspace-team.yaml`
  预置「量融统筹官」「量化风控师」「量子编译专家」「实验审计官」与 `#量融智枢实验室` 协作频道，支持单聊与群聊多步协同。

<table>
  <tr>
    <td width="50%"><img src="website/public/art/cap-1.png" alt="多资产风险图与 QUBO 映射" /><br /><sub><b>行情面板与风险图建模</b></sub></td>
    <td width="50%"><img src="website/public/art/cap-2.png" alt="QAOA 线路编译与拓扑映射" /><br /><sub><b>QAOA / QAS 变分线路编译</b></sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="website/public/art/cap-3.png" alt="天衍-287 真机回执审计" /><br /><sub><b>天衍-287 真机回执统计审计</b></sub></td>
    <td width="50%"><img src="website/public/art/cap-4.png" alt="多智能体工具链协同工作台" /><br /><sub><b>Web / 桌面双端多智能体工作台</b></sub></td>
  </tr>
</table>

---

## 快速开始（三条零门槛链路）

### 方式 1：一键启动本地 Web 工作台（推荐开发者与演示）

前提：Windows 10/11，已安装 Node.js 22.6+ 与 Python 3.11（Miniconda/Anaconda 或官方安装包）。

```powershell
# 1. 克隆到固定长期工作目录
git clone https://github.com/yuxuan6426/liangrong-nexus.git D:\liangrong-nexus
cd D:\liangrong-nexus

# 2. 复制环境变量模板（填入你自己的大模型 Key / 可选天衍密钥与 Tushare Token）
Copy-Item .env.example .env

# 3. 重建隔离 Python 3.11 科学计算环境并验证 8 道复现门禁
.\scripts\rebuild-venv.ps1

# 4. 启动本机免配对 Web 工作台（也可直接双击根目录「启动量融智枢Web版.cmd」）
.\scripts\start-qf-web.ps1
```

启动器支持多场景部署：

| 命令 | 用途 |
|---|---|
| `.\scripts\start-qf-web.ps1` | 本机免配对后台常驻并直开 `http://127.0.0.1:8799` |
| `.\scripts\start-qf-web.ps1 -Lan` | 同 Wi-Fi 局域网协作与答辩演示（打印配对链接） |
| `.\scripts\start-qf-web.ps1 -PublicUrl https://...` | 对接宝塔 / Nginx / Caddy / cloudflared 公网反代 |
| `.\scripts\start-qf-web.ps1 -Status` / `-Stop` | 查看服务与 Python 引擎状态，或一键停止后台服务 |

### 方式 2：下载 Windows 独立桌面客户端（零环境安装）

- **GitHub Release（v2.1.0）**：[QF-Bot-0.1.184-setup.exe](https://github.com/yuxuan6426/liangrong-nexus/releases/download/v2.1.0/QF-Bot-0.1.184-setup.exe)（261.87 MB）
- **国内高速镜像**：[天翼云盘（访问码 `f4ve`）](https://cloud.189.cn/web/share?code=UR7NjiERVv6j) · [夸克网盘](https://pan.quark.cn/s/39bca5482162)
- **SHA-256 校验值**：`55389f1138300752996c6eb6156d02313a120f0f3ed990dfa34c288b6bff3086`

> 首次打开后，进入左下角 **「设置 → 模型与数据源」** 填入任意本地/国内大模型 API Key、天衍连接密钥与 Tushare Pro Token，即可点击「测试连通」并直接对话工作。无源码电脑会自动在 `文档\量融智枢工作区` 创建隔离工作目录。

### 方式 3：仅跑零 Token 算法复现与回执审计

```powershell
.\.venv\Scripts\python.exe scripts\reproduce_all.py --mode fast
.\.venv\Scripts\python.exe skills\qf-hardware-receipt-auditor\scripts\receipt_auditor.py archived
```

---

## 给 AI Coding Agent 的一句话上手指令

将下面这句话发给你的 AI Agent（Google Antigravity / Codex / Claude Code / Cursor），即可自动完成克隆、环境重建、复现校验与 Web 工作台拉起：

```text
请将 https://github.com/yuxuan6426/liangrong-nexus.git 克隆到固定工作目录 D:\liangrong-nexus（macOS/Linux 用 ~/liangrong-nexus），阅读 README.md 与 AGENTS.md，依次执行 scripts/rebuild-venv.ps1（或使用 Python 3.11 安装 requirements-lock.txt 与 engine/qf_algorithm）和 scripts/reproduce_all.py --mode fast 验证 8 道零 Token 实验门禁，最后通过 scripts/start-qf-web.ps1 启动本地 Web 工作台并回报运行状态。
```

---

## 仓库目录导览

- **`app/`** · Web 与 Windows Electron 双端客户端源码
  内置受限 stdio MCP 服务（`server/qf-workspace-mcp.ts`）、天衍量子云与 Tushare Pro 原生客户端、国产 13 平台模型矩阵及展开式工具链 UI。
- **`engine/qf_algorithm/`** · 量子-经典混合组合优化算法内核
  包含数据面板清洗、Ledoit-Wolf 风险图估计、QUBO-Ising 桥接、QAOA/QAS 仿真编译与统计审计 CLI。
- **`skills/`** · 6+1 项开放标准 `SKILL.md` 技能包
  每个技能均为独立目录，内置 `SKILL.md` 说明与确定性 Python 执行脚本，可直接被任意兼容 Agent 挂载复用。
- **`dataset/`** · 冻结实验数据集与天衍-287 真机回执谱系
  提供 6 资产冻结市场面板、校准快照、1,000 条真机线路与 999 条云端对照线路的 SHA-256 血缘清单。
- **`teams/` 与 `scripts/`** · 声明式四角色团队编排与自动化脚本
  包含 `qf-workspace-team.yaml`、Web 一键启动器、`.venv` 一键重建器与 Windows 安装包构建脚本。
- **`website/`** · 官方蓝白科技风产品介绍站源码
  独立 Vite + React + Tailwind 静态站点，已自动部署至 [GitHub Pages](https://yuxuan6426.github.io/liangrong-nexus/)。

---

## 安全边界与开源协议

- **服务端硬编码安全围栏**：工作区 MCP 工具严格通过 `realpathSync` 锁定在工作区目录内，硬拦截 `.env`、`*.key`、`*.pem` 与运行时凭据文件，并对全部命令输出自动脱敏；默认外接云平台工具仅开放只读查询，不自动提交计费任务。
- **开源协议**：本项目整体采用 **GNU Affero General Public License v3.0（[AGPL-3.0](LICENSE)）** 开源发布。`app/` 中源自 `OpenMausBot` 的组件依 Apache-2.0 第 4 条完整保留原始许可文本与声明（详见 [NOTICE](NOTICE) 与 [app/LICENSE](app/LICENSE)）。
- **免责声明**：本仓库所有历史数据、回测指标与真机实验统计均仅用于科研复现与工程教学，不构成任何投资或交易建议。
