<div align="center">

<img src="website/public/art/readme-banner.png" alt="LiangRong Nexus (量融智枢)" width="100%" />

# LiangRong Nexus (量融智枢)

**Quantum-Classical Hybrid Portfolio Optimization Engine, Tianyan-287 Hardware Receipt Audit Archive & Unified Web/Desktop Multi-Agent Workbench**

[简体中文](README.md) | English · [Live Product Site](https://yuxuan6426.github.io/liangrong-nexus/) · [Windows Installer (v2.3.0)](https://github.com/yuxuan6426/liangrong-nexus/releases/tag/v2.3.0) · [AGPL-3.0 License](LICENSE)

</div>

---

## Why LiangRong Nexus

Applied quantum-finance research frequently hits three practical bottlenecks: **paper code fails to reproduce cleanly offline on commodity CPUs, superconducting quantum hardware noise lacks auditable paired benchmarks, and multi-agent workbenches lose local tool execution when accessed over the Web**.

**LiangRong Nexus** unifies four verifiable layers in one open-source repository:

- **Zero-Token Deterministic Computation (`engine/qf_algorithm/` + `dataset/`)**: Reproduces all 8 experimental gates offline on a standard CPU—spanning market panel curation, Ledoit-Wolf shrinkage risk graphs, exact QUBO-Ising Hamiltonian bridging ($4.16 \times 10^{-17}$ mapping residual across 12,516 states), XY-QAOA/QAS circuit compilation, and statistical auditing of 1,000 Tianyan-287 superconducting hardware circuits (1,024,000 shots) paired against 999 cloud benchmarks.
- **100% Web & Desktop Parity + Native Built-in Browser (`app/` + `teams/`)**: Upgraded to pure open-source `OpenMausBot v0.1.209` (`enterprise/` stripped) with a confined stdio MCP bridge (`app/server/qf-workspace-mcp.ts`), giving both local Web mode and packaged desktop builds identical workspace tooling, security boundaries, and a zero-download native Chrome CDP built-in browser with live human takeover (`Watching · Take control`).
- **Zero-Dependency Native Model & Data Integrations**: Includes a streamlined 13-platform local + Chinese official OpenAI-compatible model matrix (with live `/v1/models` probing and one-click fleet model sync) plus native HTTPS clients for **China Telecom Tianyan Quantum Cloud (`qc.zdxlz.com`)** and **Tushare Pro** (with optional custom proxy URL and one-click connectivity tests in Settings).
- **Swiss-Grid Brand Workbench & `Ctrl+B` Focus Mode (`v2.3.0`)**: Ships with 6 bespoke role/lab SVG avatars, 4 starter SVG cards, full Chinese localization with zero upstream residue, and `Ctrl+B` sidebar collapse; automatically expands a live execution panel during runs (showing localized quantum-finance & built-in browser step labels, parameter chips, and elapsed timers) and collapses cleanly into a clickable summary pill once complete.

<div align="center">
<img src="website/public/art/workflow-architecture.png" alt="LiangRong Nexus End-to-End Architecture" width="100%" />
</div>

---

## Live Product Screenshots & Deterministic Reproduction (v2.3.0)

<div align="center">
  <img src="website/public/art/readme-ui-welcome.png" alt="LiangRong Nexus v2.3.0 Swiss-Grid Welcome Workbench and Custom Role SVGs" width="100%" />
  <br /><sub><b>v2.3.0 Swiss-Grid Brand Welcome Workbench · 6 Custom Role/Lab SVGs & Ctrl+B Collapsible Sidebar</b></sub>
</div>

<br />

<table>
  <tr>
    <td width="50%"><img src="website/public/art/readme-ui-workbench.png" alt="Multi-Agent Workbench with Expandable 6-Step Tianyan Toolchain UI" /><br /><sub><b>Live Workbench & Expandable 6-Step Tianyan Toolchain (v2.3.0)</b></sub></td>
    <td width="50%"><img src="website/public/art/readme-ui-settings.png" alt="Tianyan Quantum Cloud and Tushare Pro Live Connectivity Settings" /><br /><sub><b>Tianyan Quantum Cloud (12+ Devices) & Tushare Pro Live Check (v2.3.0)</b></sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="website/public/art/readme-ui-team.png" alt="Four-Role Multi-Agent Lab Channel" /><br /><sub><b>#量融智枢实验室 · 4-Role Multi-Agent Collaboration Room (v2.3.0)</b></sub></td>
    <td width="50%"><img src="website/public/art/readme-ui-repro.png" alt="Zero-Token 8-Gate Reproduction and Tianyan-287 Audit Output" /><br /><sub><b>All 8 Zero-Token Reproduction Gates & Receipt Audit</b></sub></td>
  </tr>
</table>

---

## Core Architecture & Skill Matrix

- **Financial Panel Curation & Risk-Graph Estimation** · `skills/qf-data-panel-curator` · `skills/qf-risk-graph-estimator`
  Pulls live A-share/index daily bars via Tushare Pro into aligned return-panel CSVs and estimates Ledoit-Wolf shrinkage covariance matrices and directed risk spillover graphs.
- **Exact QUBO-Ising Bridge & Adaptive XY-QAOA Compiler** · `skills/qf-qubo-ising-bridge` · `skills/qf-qaoa-qas-compiler`
  Maps discrete portfolio selection into exact Ising Hamiltonians ($4.16 \times 10^{-17}$ identity error across 12,516 states) and compiles zero-SWAP hardware-aware QCIS/OpenQASM circuits.
- **Tianyan-287 Hardware Receipt Auditor & Reproducer** · `skills/qf-hardware-receipt-auditor` · `skills/qf-experiment-reproducer`
  Independently audits archived 1,000 hardware circuits (1,024,000 shots) and 999 cloud circuits (1,022,976 shots) for total-variation distance, k-hot feasibility, and Holm-Bonferroni adjusted significance.
- **4-Role Multi-Agent Research Team** · `teams/qf-workspace-team.yaml`
  Pre-configured with Chief Coordinator, Quant Risk Specialist, Quantum Compiler Specialist, and Experimental Auditor collaborating inside the `#量融智枢实验室` room.

<table>
  <tr>
    <td width="50%"><img src="website/public/art/readme-cap-3.png" alt="Directed Risk Graph and Exact QUBO-Ising Bridge" /><br /><sub><b>Directed Risk Graph & Exact QUBO-Ising Bridge (4.16×10⁻¹⁷)</b></sub></td>
    <td width="50%"><img src="website/public/art/readme-cap-4.png" alt="XY-QAOA Zero-SWAP Compilation and Tianyan-287 Audit" /><br /><sub><b>XY-QAOA Zero-SWAP Compilation & Tianyan-287 Paired Audit</b></sub></td>
  </tr>
</table>

<details>
<summary>Expand Swiss Grid Pure-Vector Blueprint Figures (Paper / Deck Ready)</summary>

- [Fig. 01 · End-to-End Quantum-Finance System Architecture (SVG)](website/public/art/blueprint/liangrong-fig1-architecture-zh.svg) · [2× PNG](website/public/art/blueprint/liangrong-fig1-architecture-zh@2x.png)
- [Fig. 02 · Unified Web & Desktop Confined MCP Architecture (SVG)](website/public/art/blueprint/liangrong-fig2-mcp-parity-zh.svg) · [2× PNG](website/public/art/blueprint/liangrong-fig2-mcp-parity-zh@2x.png)
- [Fig. 03 · v2.1.0 Open-Source Release Blueprint Card (SVG)](website/public/art/blueprint/liangrong-fig3-launch-card-zh.svg) · [2× PNG](website/public/art/blueprint/liangrong-fig3-launch-card-zh@2x.png)

</details>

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

- **Fast China Mirrors (Recommended)**: [Tianyi Cloud (code `59kv`)](https://cloud.189.cn/web/share?code=73uYr2QJNVVv) · [Quark Drive](https://pan.quark.cn/s/25931fb99479) (`量融智枢-2.3.0-setup.exe`, `309.62 MB`)
- **GitHub Release (`v2.3.0`)**: [LiangRong-Nexus-2.3.0-setup.exe](https://github.com/yuxuan6426/liangrong-nexus/releases/download/v2.3.0/LiangRong-Nexus-2.3.0-setup.exe) ([Release Notes](https://github.com/yuxuan6426/liangrong-nexus/releases/tag/v2.3.0))
- **SHA-256**: `c44c1250e6a3d7e570b4ae77ee28f5de3f207185526dd441ff83c41f77362a7f`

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
  Core modules for panel validation, Ledoit-Wolf risk graphs, QUBO-Ising exact conversion, XY-QAOA/QAS compilation, and paired statistical receipt verification.
- **`skills/`** · 6+1 Open-Standard `SKILL.md` Skill Packages
  Self-contained skill folders with deterministic Python entrypoints ready for any `SKILL.md`-compatible agent runtime.
- **`teams/`** · 4-Role Multi-Agent Team Definitions & Avatars
  Includes `qf-workspace-team.yaml` and the `qf-quantum-finance/` team package.
- **`dataset/`** · Frozen Benchmark & Tianyan-287 Hardware Receipt Archive
  6,098 SHA-256 audited files covering paired hardware and cloud circuits with complete query provenance.
- **`website/`** · Standalone Static Product Showcase Source
  Zero-backend React + Tailwind site deployed to [yuxuan6426.github.io/liangrong-nexus](https://yuxuan6426.github.io/liangrong-nexus/).

---

## License & Attribution

- Distributed under the **[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)**.
- The `app/` client builds upon the open-source Apache-2.0 [OpenMausBot](https://github.com/milind-soni/OpenMausBot) framework; upstream Apache-2.0 licensing and attribution are preserved in [`app/LICENSE`](app/LICENSE) and root [`NOTICE`](NOTICE).
- Security note: Both the public repository and the Windows installer passed forensic zero-leak credential audits. Never commit personal `.env` files or API tokens to public repositories.
