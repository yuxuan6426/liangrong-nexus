<div align="center">

<img src="website/public/art/readme-banner.png" alt="LiangRong Nexus (量融智枢)" width="100%" />

# LiangRong Nexus (量融智枢)

**Quantum-Classical Hybrid Portfolio Optimization Engine, Tianyan-287 Hardware Receipt Audit Archive & Unified Web/Desktop Multi-Agent Workbench**

[简体中文](README.md) | English · [Live Product Site](https://yuxuan6426.github.io/liangrong-nexus/) · [Windows Installer (v2.1.0)](https://github.com/yuxuan6426/liangrong-nexus/releases/tag/v2.1.0) · [AGPL-3.0 License](LICENSE)

</div>

---

## Why LiangRong Nexus

Applied quantum-finance research frequently hits three practical bottlenecks: **paper code fails to reproduce cleanly offline on commodity CPUs, superconducting quantum hardware noise lacks auditable paired benchmarks, and multi-agent workbenches lose local tool execution when accessed over the Web**.

**LiangRong Nexus** unifies four verifiable layers in one open-source repository:

- **Zero-Token Deterministic Computation (`engine/qf_algorithm/` + `dataset/`)**: Reproduces all 8 experimental gates in under 15 seconds on a standard CPU—spanning market panel curation, Ledoit-Wolf shrinkage risk graphs, exact QUBO-Ising Hamiltonian bridging (energy residual $< 10^{-11}$), QAOA/QAS circuit compilation, and statistical auditing of 1,000 Tianyan-287 superconducting hardware circuits (1,024,000 shots) paired against 999 cloud benchmarks.
- **100% Parity Between Local Web & Windows Desktop (`app/` + `teams/`)**: A built-in confined stdio MCP bridge (`app/server/qf-workspace-mcp.ts`) decouples workspace file access and Python skill execution from Electron GUI drivers, giving the browser Web mode and the packaged Windows app identical agent capabilities.
- **Zero-Dependency Native Model & Data Integrations**: Includes a streamlined 13-platform local + Chinese official OpenAI-compatible model matrix (with live `/v1/models` probing and one-click fleet model sync) plus native HTTPS clients for **China Telecom Tianyan Quantum Cloud (`qc.zdxlz.com`)** and **Tushare Pro** (with optional custom proxy URL and one-click connectivity tests in Settings).
- **Expandable Quantum-Finance Toolchain UI**: Automatically expands a live terminal-style execution panel during runs (showing domain stage icons, parameter chips, and live elapsed timers) and collapses cleanly into a clickable summary pill once the final answer completes.

<div align="center">
<img src="website/public/art/workflow-pipeline.svg" alt="LiangRong Nexus End-to-End Architecture" width="100%" />
</div>

---

## Core Capabilities

- **Financial Panel Curation & Risk-Graph Estimation** · `skills/qf-data-panel-curator` · `skills/qf-risk-graph-estimator`
  Pulls live A-share/index daily bars via Tushare Pro into aligned return-panel CSVs and estimates Ledoit-Wolf shrinkage covariance matrices and sparse correlation risk graphs.
- **Exact QUBO-Ising Bridge & Adaptive QAOA/QAS Compiler** · `skills/qf-qubo-ising-bridge` · `skills/qf-qaoa-qas-compiler`
  Maps discrete portfolio selection into exact Ising Hamiltonians, validates exact ground-state energies, and compiles hardware-aware CQASM/OpenQASM circuits with gate-depth telemetry.
- **Tianyan-287 Hardware Receipt Auditor & Reproducer** · `skills/qf-hardware-receipt-auditor` · `skills/qf-experiment-reproducer`
  Independently audits archived 1,000 hardware circuits (1,024,000 shots) and 999 cloud circuits (1,022,976 shots) for total-variation distance, k-hot feasibility, and Holm-Bonferroni adjusted significance.
- **4-Role Multi-Agent Research Team** · `teams/qf-workspace-team.yaml`
  Pre-configured with Chief Coordinator, Quant Risk Specialist, Quantum Compiler Specialist, and Experimental Auditor collaborating inside the `#量融智枢实验室` room.

<table>
  <tr>
    <td width="50%"><img src="website/public/art/cap-1.png" alt="Risk Graph and QUBO Mapping" /><br /><sub><b>Financial Panel & Risk-Graph Modeling</b></sub></td>
    <td width="50%"><img src="website/public/art/cap-2.png" alt="QAOA and QAS Circuit Compilation" /><br /><sub><b>Adaptive QAOA / QAS Circuit Compiler</b></sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="website/public/art/cap-3.png" alt="Tianyan-287 Hardware Receipt Audit" /><br /><sub><b>Tianyan-287 Hardware Receipt Auditing</b></sub></td>
    <td width="50%"><img src="website/public/art/cap-4.png" alt="Unified Web and Desktop Multi-Agent Workbench" /><br /><sub><b>Unified Web & Desktop Agent Workbench</b></sub></td>
  </tr>
</table>

---

## Quick Start (Three Frictionless Paths)

### Option 1: One-Click Local Web Workbench (Recommended for Developers & Demos)

Prerequisites: Windows 10/11 (or macOS/Linux with Node.js 22.6+ and Python 3.11).

```powershell
# 1. Clone into a permanent workspace root
git clone https://github.com/yuxuan6426/liangrong-nexus.git D:\liangrong-nexus
cd D:\liangrong-nexus

# 2. Copy environment template and add your own LLM / optional Tianyan & Tushare keys
Copy-Item .env.example .env

# 3. Rebuild isolated Python 3.11 environment and verify all 8 zero-Token gates
.\scripts\rebuild-venv.ps1

# 4. Launch local no-pairing Web UI (or double-click 启动量融智枢Web版.cmd)
.\scripts\start-qf-web.ps1
```

Web launcher modes:

| Command | Purpose |
|---|---|
| `.\scripts\start-qf-web.ps1` | Background local daemon opening `http://127.0.0.1:8799` |
| `.\scripts\start-qf-web.ps1 -Lan` | Wi-Fi LAN pairing link for teammates & live demos |
| `.\scripts\start-qf-web.ps1 -PublicUrl https://...` | Reverse-proxy mode for Nginx / Caddy / cloudflared |
| `.\scripts\start-qf-web.ps1 -Status` / `-Stop` | Check live server & Python status or stop daemon |

### Option 2: Standalone Windows Desktop Installer (Zero Environment Setup)

- **GitHub Release (`v2.1.0`)**: [QF-Bot-0.1.184-setup.exe](https://github.com/yuxuan6426/liangrong-nexus/releases/download/v2.1.0/QF-Bot-0.1.184-setup.exe) (261.87 MB)
- **Fast China Mirrors**: [Tianyi Cloud (code `f4ve`)](https://cloud.189.cn/web/share?code=UR7NjiERVv6j) · [Quark Drive](https://pan.quark.cn/s/39bca5482162)
- **SHA-256**: `55389f1138300752996c6eb6156d02313a120f0f3ed990dfa34c288b6bff3086`

Open **Settings → Models & Data Sources** to configure your local/cloud LLM key, optional Tianyan Quantum Cloud key, and Tushare Pro token with one-click live connectivity verification. On machines without the repository source, the app automatically initializes `~/Documents/量融智枢工作区`.

### Option 3: Headless Zero-Token Scientific Reproduction

```powershell
.\.venv\Scripts\python.exe scripts\reproduce_all.py --mode fast
.\.venv\Scripts\python.exe skills\qf-hardware-receipt-auditor\scripts\receipt_auditor.py archived
```

---

## One-Sentence AI Coding Agent Prompt

Paste this prompt into Google Antigravity, Codex, Claude Code, or Cursor to bootstrap and verify the entire workspace automatically:

```text
Clone https://github.com/yuxuan6426/liangrong-nexus.git into a permanent workspace root at D:\liangrong-nexus (or ~/liangrong-nexus on macOS/Linux), read README.en.md and AGENTS.md, set up the Python 3.11 environment via scripts/rebuild-venv.ps1 (or install requirements-lock.txt and engine/qf_algorithm), run scripts/reproduce_all.py --mode fast to verify all 8 zero-Token gates, and start the local Web workbench with scripts/start-qf-web.ps1.
```

---

## Repository Map

- **`app/`** · Unified Web & Windows Electron Client
  Built-in confined stdio MCP bridge (`server/qf-workspace-mcp.ts`), native Tianyan & Tushare HTTPS clients, 13-platform LLM provider matrix, and expandable toolchain UI.
- **`engine/qf_algorithm/`** · Quantum-Classical Portfolio Engine
  Core modules for panel validation, Ledoit-Wolf risk graphs, QUBO-Ising exact conversion, QAOA/QAS compilation, and paired statistical receipt verification.
- **`skills/`** · 6+1 Open-Standard `SKILL.md` Skill Packages
  Self-contained skill folders with deterministic Python entrypoints ready for any `SKILL.md`-compatible agent runtime.
- **`dataset/`** · Frozen Benchmarks & Tianyan-287 Receipt Lineage
  Archived 6-asset financial panel, calibration snapshots, and SHA-256 verified receipts covering 1,000 hardware circuits and 999 paired cloud circuits.
- **`teams/` & `scripts/`** · Declarative Team Manifest & Automation
  4-role agent configuration (`qf-workspace-team.yaml`), dual-mode Web launcher, `.venv` rebuilder, and Windows installer packager.
- **`website/`** · Product Showcase Website Source
  Standalone Vite + React + Tailwind showcase published on [GitHub Pages](https://yuxuan6426.github.io/liangrong-nexus/).

---

## Security Boundaries & License

- **Hardcoded Server-Side Security Fence**: The built-in MCP workspace server enforces `realpathSync` confinement inside `workspaceRoot`, blocks `.env`, `*.key`, `*.pem`, and runtime credential stores in both file and shell tools, and dynamically redacts secret values from subprocess outputs. Built-in cloud data tools are read-only by default and never submit paid jobs automatically.
- **License**: Released as a whole under the **GNU Affero General Public License v3.0 ([AGPL-3.0](LICENSE))**. Portions of `app/` derived from `OpenMausBot` preserve their original Apache License 2.0 terms and notices in [app/LICENSE](app/LICENSE) and [NOTICE](NOTICE) in full compliance with Apache-2.0 Section 4.
- **Disclaimer**: All datasets, backtest outputs, and quantum hardware audit statistics are provided strictly for research reproducibility and educational purposes and do not constitute financial or investment advice.
