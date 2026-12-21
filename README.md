<div align="center">

<img src="website/public/art/readme-banner.png" alt="量融智枢 · LiangRong Nexus" width="100%" />

# 量融智枢 · LiangRong Nexus

**面向真实金融风控与投研的量子-经典混合组合优化引擎、天衍-287 真机回执审计库与 Web/桌面双端一致多智能体工作台**

简体中文 | [English](README.en.md) · [在线产品页](https://yuxuan6426.github.io/liangrong-nexus/) · [Windows 安装包 (v2.3.0)](https://github.com/yuxuan6426/liangrong-nexus/releases/tag/v2.3.0) · [AGPL-3.0 协议](LICENSE)

</div>

---

## 为什么做「量融智枢」

在真实的金融组合优化与量子计算研究中，研究者往往在三处卡壳：**算法论文代码无法在普通电脑上离线复现、真实超导量子硬件的噪声与经典求解缺少可审计对照、以及多智能体工作台在 Web 端与桌面客户端之间能力割裂**。

**量融智枢（LiangRong Nexus）** 将四层能力整合进同一个可复现开源仓库：

- **零 Token 确定性计算内核（`engine/qf_algorithm/` + `dataset/`）**：普通 CPU 即可离线完成 8 道全链路复现门禁，覆盖行情清洗、Ledoit-Wolf 收缩协方差与稀疏风险图、QUBO-Ising 精确代数桥接（映射误差 $4.16 \times 10^{-17}$）、XY-QAOA/QAS 变分线路编译与天衍-287 超导真机 1,000 线路（1,024,000 shots）配对回执统计审计。
- **Web 端与 Windows 桌面端 100% 一致体验 + 原生内置浏览器（`app/` + `teams/`）**：基于 `OpenMausBot v0.1.209` 纯开源版（已移除 `enterprise/`）与内置受限 stdio MCP 桥接层（`app/server/qf-workspace-mcp.ts`）彻底解耦桌面 GUI 依赖，无论双击 `启动量融智枢Web版.cmd` 还是桌面客户端，四位领域智能体均具备同等的工作区读写、技能调用、安全围栏，以及开箱即用的原生 Chrome CDP 内置浏览器与「正在观看 · 接管控制」人机协同面板。
- **原生零依赖国产大模型与数据源直连**：内置本地路由 + 12 家国内主流官方大模型接入矩阵（支持实时拉取模型 ID 与一键全局切换），以及零 Python 依赖的**中国电信天衍量子计算云平台（`qc.zdxlz.com`）**与 **Tushare Pro（支持自定义网关）**原生客户端，支持设置页一键连通验真与对话只读直连。
- **Swiss-Grid 蓝白品牌工作台与 `Ctrl+B` 沉浸式体验（`v2.3.0` 焕新）**：内置 6 枚定制角色/实验室 SVG 图标与 4 枚任务启动器图标、全量中文本地化深度去噪、`Ctrl+B` 侧栏整栏收纳；运行期间自动展开「量子金融工具链执行流」逐条展示领域环节名（含内置浏览器访问/快照/导航中文标签）、等宽参数胶囊与实时耗时，回复完成后自动收起为单行摘要条，随时点击展开查看每步回执。

<div align="center">
<img src="website/public/art/workflow-architecture.png" alt="量融智枢全链路系统架构" width="100%" />
</div>

---

## 真实产品界面与复现实拍（v2.3.0）

<div align="center">
  <img src="website/public/art/readme-ui-welcome.png" alt="量融智枢 v2.3.0 Swiss-Grid 蓝白品牌欢迎页与定制角色图标" width="100%" />
  <br /><sub><b>v2.3.0 Swiss-Grid 蓝白品牌欢迎页 · 6 枚定制角色/实验室 SVG 图标与 Ctrl+B 沉浸侧栏（实拍）</b></sub>
</div>

<br />

<table>
  <tr>
    <td width="50%"><img src="website/public/art/readme-ui-workbench.png" alt="多角色量子金融工作台与展开式工具链实景" /><br /><sub><b>多角色工作台与展开式 6 步天衍工具链（v2.3.0 实拍）</b></sub></td>
    <td width="50%"><img src="website/public/art/readme-ui-settings.png" alt="天衍量子云、Tushare Pro 与国产模型接入实景" /><br /><sub><b>天衍 12+ 台算力 + Tushare Pro 一键连通验真（v2.3.0 实拍）</b></sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="website/public/art/readme-ui-team.png" alt="量融智枢实验室四角色多智能体协同频道" /><br /><sub><b>#量融智枢实验室 · 四角色多智能体协同频道（v2.3.0 实拍）</b></sub></td>
    <td width="50%"><img src="website/public/art/readme-ui-repro.png" alt="8 道零 Token 科学复现门禁与天衍-287 回执审计实景" /><br /><sub><b>8 道零 Token 科学复现门禁与回执对账（实拍）</b></sub></td>
  </tr>
</table>

---

## 核心技术架构与技能矩阵

- **多资产行情面板与风险图估计** · `skills/qf-data-panel-curator` · `skills/qf-risk-graph-estimator`
  支持 Tushare Pro 实时拉取 A 股/指数日线并一键落盘为对齐收益率面板 CSV，构建 Ledoit-Wolf 解析收缩协方差与有向风险溢出图。
- **QUBO-Ising 精确映射与自适应 XY-QAOA 编译** · `skills/qf-qubo-ising-bridge` · `skills/qf-qaoa-qas-compiler`
  将离散投资组合优化严格转化为 Ising 哈密顿量（12,516 态严格恒等），并导出兼容天衍超导芯片拓扑的零 SWAP QCIS/OpenQASM 线路与门深度统计。
- **天衍-287 真机回执统计审计与零 Token 复现** · `skills/qf-hardware-receipt-auditor` · `skills/qf-experiment-reproducer`
  客观复核 1,000 条天衍-287 真机线路（1,024,000 shots）与 999 条云端配对线路（1,022,976 shots）的 TV 误差、可行解率与 Holm-Bonferroni 校正显著性。
- **四角色量子金融多智能体协作团队** · `teams/qf-workspace-team.yaml`
  预置「量融统筹官」「量化风控师」「量子编译专家」「实验审计官」与 `#量融智枢实验室` 协作频道，支持单聊与群聊多步协同。

<table>
  <tr>
    <td width="50%"><img src="website/public/art/readme-cap-3.png" alt="风险图估计与 QUBO-Ising 数学桥" /><br /><sub><b>风险图估计与 QUBO-Ising 精确数学桥（4.16×10⁻¹⁷）</b></sub></td>
    <td width="50%"><img src="website/public/art/readme-cap-4.png" alt="XY-QAOA 线路编译与天衍-287 真机审计" /><br /><sub><b>XY-QAOA 零 SWAP 编译与天衍-287 真机统计审计</b></sub></td>
  </tr>
</table>

<details>
<summary>展开查看出版级瑞士网格纯矢量架构蓝图（Swiss Blueprint SVG · 论文 / 答辩可用）</summary>

- [Fig. 01 · 端到端量子金融多智能体系统架构 (SVG)](website/public/art/blueprint/liangrong-fig1-architecture-zh.svg) · [2× PNG](website/public/art/blueprint/liangrong-fig1-architecture-zh@2x.png)
- [Fig. 02 · Web / 桌面双端一致受限 MCP 工具链架构 (SVG)](website/public/art/blueprint/liangrong-fig2-mcp-parity-zh.svg) · [2× PNG](website/public/art/blueprint/liangrong-fig2-mcp-parity-zh@2x.png)
- [Fig. 03 · v2.1.0 开源发布蓝图卡片 (SVG)](website/public/art/blueprint/liangrong-fig3-launch-card-zh.svg) · [2× PNG](website/public/art/blueprint/liangrong-fig3-launch-card-zh@2x.png)

</details>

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

- **国内高速镜像（推荐）**：[天翼云盘（访问码 `59kv`）](https://cloud.189.cn/web/share?code=73uYr2QJNVVv) · [夸克网盘](https://pan.quark.cn/s/25931fb99479)（`量融智枢-2.3.0-setup.exe`，`309.62 MB`）
- **GitHub Release（`v2.3.0`）**：[LiangRong-Nexus-2.3.0-setup.exe](https://github.com/yuxuan6426/liangrong-nexus/releases/download/v2.3.0/LiangRong-Nexus-2.3.0-setup.exe)（[查看 v2.3.0 发布页](https://github.com/yuxuan6426/liangrong-nexus/releases/tag/v2.3.0)）
- **SHA-256 校验值**：`c44c1250e6a3d7e570b4ae77ee28f5de3f207185526dd441ff83c41f77362a7f`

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
  包含数据面板清洗、Ledoit-Wolf 风险图估计、QUBO-Ising 桥接、XY-QAOA/QAS 仿真编译与统计审计 CLI。
- **`skills/`** · 6+1 项开放标准 `SKILL.md` 技能包
  每个技能均为独立目录，内置 `SKILL.md` 说明与确定性 Python 执行脚本，可直接被任意兼容 Agent 挂载复用。
- **`teams/`** · 4 角色多智能体团队配置与头像资产
  提供 `qf-workspace-team.yaml` 与 `qf-quantum-finance/` 完整角色定义。
- **`dataset/`** · 冻结基准与天衍-287 真机配对回执档案
  包含 6,098 份具备 SHA-256 清单与完整查询谱系的冻结实验与真机测量回执。
- **`website/`** · 独立蓝白科技风静态产品介绍页源码
  零后端依赖，通过 `gh-pages` 自动托管至 [yuxuan6426.github.io/liangrong-nexus](https://yuxuan6426.github.io/liangrong-nexus/)。

---

## 开源协议与致谢

- 本项目整体基于 **[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)** 开源发布。
- `app/` 目录基于开源 Apache-2.0 项目 [OpenMausBot](https://github.com/milind-soni/OpenMausBot) 二次开发，原始 Apache-2.0 协议文本完整保留于 [`app/LICENSE`](app/LICENSE) 与根目录 [`NOTICE`](NOTICE)。
- 安全声明：本项目仓库与安装包均经严格脱敏零泄露审计，不含任何内嵌 API Key / Token；请勿将包含个人凭据的 `.env` 提交至公共仓库。
