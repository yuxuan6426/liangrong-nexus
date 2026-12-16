# LiangRong Nexus Client (`app/`)

This directory contains the unified Web and Windows Electron desktop client for **LiangRong Nexus (量融智枢)**, built on top of the open-source Apache-2.0 [OpenMausBot](https://github.com/milind-soni/OpenMausBot) framework.

## Key Additions for LiangRong Nexus

- **Confined Workspace MCP Bridge** (`server/qf-workspace-mcp.ts`): Exposes workspace file I/O, Python skill execution, and native read-only cloud queries to both Web and Desktop clients with identical security boundaries.
- **Native Tianyan & Tushare Pro Clients** (`server/qf-tianyan-client.ts`, `server/qf-tushare-client.ts`): Zero-dependency HTTPS clients with live Settings connectivity checks and automatic credential redaction.
- **Streamlined Domestic + Local Model Matrix** (`src/lib/qf-domestic-providers.ts`): Local routes plus 12 official domestic OpenAI-compatible platforms with live `/v1/models` probing.
- **Expandable Quantum-Finance Toolchain UI** (`src/components/QfToolchainRun.tsx`, `src/lib/qf-tool-labels.ts`).

## Licensing & Attribution

- Upstream OpenMausBot files remain under **Apache-2.0** (see [LICENSE](LICENSE) and root [NOTICE](../NOTICE)).
- The combined LiangRong Nexus work is distributed under **GNU AGPL-3.0** (see root [LICENSE](../LICENSE)).

## Development

See the repository root [README.md](../README.md) / [README.en.md](../README.en.md) and [AGENTS.md](../AGENTS.md).
