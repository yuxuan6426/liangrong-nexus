# LiangRong Nexus (量融智枢) — Workspace Collaboration Guide

This repository (`liangrong-nexus`) is the open-source distribution of **LiangRong Nexus (量融智枢)** under **GNU AGPL-3.0**:
1. **`dataset/` + `engine/qf_algorithm/`**: Zero-Token, lightweight (<15s CPU) reproducible financial-panel, risk-graph, QUBO/Ising, QAOA/QAS, and Tianyan-287 receipt auditing engine.
2. **`skills/`**: 6+1 open-standard `SKILL.md` executable quantum-finance and statistical auditing skills.
3. **`app/` + `teams/`**: Unified Web + Windows Desktop multi-agent workbench with built-in stdio MCP workspace bridge (`qf-workspace-mcp.ts`), native China Telecom Tianyan Quantum Cloud & Tushare Pro read-only clients, 13-platform local/domestic LLM matrix, and expandable quantum-finance toolchain UI.
4. **`website/`**: Standalone blue-white product showcase site (Vite + React + Tailwind).

## Environment & Security Red Lines
- **Python 3.11**: Use a dedicated `.venv` (`scripts/rebuild-venv.ps1`) or Conda Python 3.11; avoid WindowsApps placeholder shims.
- **Secret Isolation**: Keep API keys and tokens strictly in local `.env` (git-ignored) or encrypted runtime credentials via the Settings UI. Never print, log, or commit any secret value.
- **Empirical Honesty**: Label local recomputation as `LOCAL_VERIFIED`; cite archived superconducting hardware evidence strictly from `dataset/` receipts with traceable Query IDs and SHA-256 lineage.
