#!/usr/bin/env node
/**
 * 量融智枢 (Q-Fintelligence) 统一内置工作区与量子金融技能 MCP 服务 (stdio JSON-RPC 2.0)
 *
 * 设计原则：
 * 1. Web 端与封装桌面端共用同一套本地工作区读写与 Python 技能执行链路，零依赖 Electron GUI 驱动；
 * 2. 工作区全自动放行免审批弹窗，同时在服务端硬编码守死安全边界：
 *    - 严格限制所有路径在 workspaceRoot 内（含 realpath 符号链接校验）；
 *    - 严禁读取、写入或列举 .env / *.key / *.pem / 凭据文件；
 *    - 自动脱敏命令输出中的敏感环境变量值；
 * 3. 自动兜底：有源码仓库时锁定仓库目录，无源码独立安装时自动创建并使用「文档/量融智枢工作区」。
 */

import { spawn } from "node:child_process";
import { existsSync, lstatSync, mkdirSync, readdirSync, readFileSync, realpathSync, statSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { basename, dirname, extname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { createInterface } from "node:readline";
import { getEffectiveTianyanKey } from "./qf-quantum-key.ts";
import {
  fetchTianyanExperimentCircuits,
  fetchTianyanMachineConfig,
  queryTianyanExperiments,
  testTianyanConnection,
} from "./qf-tianyan-client.ts";
import { callTushareApi, DEFAULT_TUSHARE_API_URL, testTushareConnection } from "./qf-tushare-client.ts";
import { getEffectiveTushareConfig } from "./qf-tushare-token.ts";

const PROTOCOL_VERSION = "2024-11-05";
const MAX_READ_BYTES = 128 * 1024;
const MAX_WRITE_BYTES = 4 * 1024 * 1024;
const MAX_CMD_OUTPUT_CHARS = 32_000;
const DEFAULT_CMD_TIMEOUT_SEC = 60;
const MAX_CMD_TIMEOUT_SEC = 180;

const SKILL_SCRIPTS: Readonly<Record<string, string>> = {
  "qf-data-panel-curator": "skills/qf-data-panel-curator/scripts/panel_tool.py",
  "qf-risk-graph-estimator": "skills/qf-risk-graph-estimator/scripts/risk_graph_tool.py",
  "qf-qubo-ising-bridge": "skills/qf-qubo-ising-bridge/scripts/bridge_tool.py",
  "qf-qaoa-qas-compiler": "skills/qf-qaoa-qas-compiler/scripts/qaoa_qas_tool.py",
  "qf-hardware-receipt-auditor": "skills/qf-hardware-receipt-auditor/scripts/receipt_auditor.py",
  "qf-experiment-reproducer": "skills/qf-experiment-reproducer/scripts/reproduce_skill.py",
  "bocha-web-search": "skills/bocha-web-search/scripts/bocha_search.py",
  "reproduce-all": "scripts/reproduce_all.py",
};

const SECRET_ENV_NAMES = [
  "DEEPSEEK_API_KEY",
  "OPENAI_API_KEY",
  "OPENAI_COMPAT_API_KEY",
  "OPENDEV_API_KEY",
  "MINIMAX_API_KEY",
  "ANTHROPIC_API_KEY",
  "BOCHA_API_KEY",
  "TIANYAN_API_KEY",
  "TIANYAN_CONNECTION_KEY",
  "TIANYAN287_CONNECTION_KEY",
  "TIANYAN176_CONNECTION_KEY",
  "TIANYAN176_2_CONNECTION_KEY",
  "TUSHARE_TOKEN",
  "GH_TOKEN",
  "GITHUB_TOKEN",
] as const;

const FORBIDDEN_BASENAMES = new Set([
  ".env",
  "credentials.json",
  "credentials.toml",
  "passwords.txt",
  "qf-quantum-credentials.json",
  "qf-tushare-credentials.json",
]);

function isForbiddenPath(relPosix: string): boolean {
  const parts = relPosix.split("/").filter(Boolean);
  for (const part of parts) {
    const low = part.toLowerCase();
    if (FORBIDDEN_BASENAMES.has(low)) return true;
    if (low.startsWith(".env.") && low !== ".env.example") return true;
    if (low.endsWith(".key") || low.endsWith(".pem") || low.endsWith(".pfx") || low.endsWith(".p12")) return true;
  }
  const normalized = relPosix.toLowerCase();
  if (normalized === ".runtime/qf-bot-data" || normalized.startsWith(".runtime/qf-bot-data/")) return true;
  if (normalized === ".git" || normalized.startsWith(".git/")) return true;
  return false;
}

function resolveWorkspaceRoot(): { root: string; mode: "repo" | "documents-fallback" } {
  const candidates = [
    process.env.QF_WORKSPACE_ROOT?.trim(),
    process.env.QF_BOT_CWD?.trim(),
  ].filter((p): p is string => Boolean(p));

  for (const candidate of candidates) {
    try {
      if (existsSync(candidate) && statSync(candidate).isDirectory()) {
        return { root: realpathSync(candidate), mode: "repo" };
      }
    } catch {
      // Try next
    }
  }

  const fallback = join(homedir(), "Documents", "量融智枢工作区");
  mkdirSync(fallback, { recursive: true });
  return { root: realpathSync(fallback), mode: "documents-fallback" };
}

function isWindowsAppsShim(exePath: string): boolean {
  return /\\Microsoft\\WindowsApps\\python/i.test(exePath);
}

function resolveQfPython(workspaceRoot: string): string | null {
  const home = homedir();
  const candidates = [
    process.env.QF_PYTHON_EXE?.trim(),
    join(workspaceRoot, ".venv", "Scripts", "python.exe"),
    join(workspaceRoot, ".venv", "bin", "python"),
    join(home, ".conda", "envs", "myx-archive-py311", "python.exe"),
    "C:\\ProgramData\\miniconda3\\python.exe",
    join(home, "miniconda3", "python.exe"),
    join(home, "anaconda3", "python.exe"),
    "C:\\ProgramData\\anaconda3\\python.exe",
  ].filter((p): p is string => Boolean(p));

  for (const candidate of candidates) {
    if (!isWindowsAppsShim(candidate) && existsSync(candidate)) return candidate;
  }
  const pathEnv = process.env.PATH || "";
  const sepChar = process.platform === "win32" ? ";" : ":";
  const exeName = process.platform === "win32" ? "python.exe" : "python3";
  for (const dir of pathEnv.split(sepChar)) {
    const trimmed = dir.trim();
    if (!trimmed) continue;
    const candidate = join(trimmed, exeName);
    if (!isWindowsAppsShim(candidate) && existsSync(candidate)) return candidate;
  }
  return null;
}

const WORKSPACE = resolveWorkspaceRoot();
const WORKSPACE_ROOT = WORKSPACE.root;

function isInsideRoot(targetReal: string): boolean {
  const rel = relative(WORKSPACE_ROOT, targetReal);
  return rel === "" || (!rel.startsWith("..") && !isAbsolute(rel));
}

function resolveSafePath(rawPath: string | undefined, opts: { allowMissing?: boolean } = {}): { abs: string; relPosix: string } {
  const cleaned = (rawPath ?? "").trim();
  const candidate = !cleaned || cleaned === "." ? WORKSPACE_ROOT : isAbsolute(cleaned) ? resolve(cleaned) : resolve(WORKSPACE_ROOT, cleaned);
  if (!isInsideRoot(candidate)) {
    throw new Error(`路径越界：仅允许访问工作区目录（${WORKSPACE_ROOT}）内的文件。`);
  }

  let verified = candidate;
  if (existsSync(candidate)) {
    verified = realpathSync(candidate);
    if (!isInsideRoot(verified)) {
      throw new Error("符号链接指向工作区外部，已拒绝访问。");
    }
  } else if (opts.allowMissing) {
    let parent = dirname(candidate);
    while (!existsSync(parent)) {
      const next = dirname(parent);
      if (next === parent) break;
      parent = next;
    }
    if (existsSync(parent)) {
      const realParent = realpathSync(parent);
      if (!isInsideRoot(realParent)) {
        throw new Error("目标父目录位于工作区外部，已拒绝写入。");
      }
    }
  } else {
    throw new Error(`未找到路径：${cleaned || "."}`);
  }

  const relPosix = relative(WORKSPACE_ROOT, verified).split(sep).join("/");
  if (relPosix && isForbiddenPath(relPosix)) {
    throw new Error("安全策略禁止读取或修改 .env、私钥或凭据文件。");
  }
  return { abs: verified, relPosix };
}

function resolveLiveTianyanKey(): string {
  const dataDir = process.env.QF_DATA_DIR?.trim();
  if (dataDir) {
    const key = getEffectiveTianyanKey(dataDir);
    if (key) return key;
  }
  return (
    process.env.TIANYAN_API_KEY?.trim() ||
    process.env.TIANYAN_CONNECTION_KEY?.trim() ||
    process.env.TIANYAN287_CONNECTION_KEY?.trim() ||
    process.env.TIANYAN176_CONNECTION_KEY?.trim() ||
    ""
  );
}

function resolveLiveTushareConfig(): { token: string; apiUrl: string } {
  const dataDir = process.env.QF_DATA_DIR?.trim();
  if (dataDir) {
    return getEffectiveTushareConfig(dataDir);
  }
  return {
    token: (process.env.TUSHARE_TOKEN ?? "").trim(),
    apiUrl: (process.env.TUSHARE_API_URL ?? "").trim() || DEFAULT_TUSHARE_API_URL,
  };
}

function scrubSecrets(text: string): string {
  let out = text;
  const liveTianyan = resolveLiveTianyanKey();
  if (liveTianyan && liveTianyan.length >= 6) {
    out = out.split(liveTianyan).join("[REDACTED]");
  }
  const liveTushare = resolveLiveTushareConfig().token;
  if (liveTushare && liveTushare.length >= 6) {
    out = out.split(liveTushare).join("[REDACTED]");
  }
  for (const name of SECRET_ENV_NAMES) {
    const val = process.env[name]?.trim();
    if (val && val.length >= 6) {
      out = out.split(val).join("[REDACTED]");
    }
  }
  out = out.replace(/\bsk-[A-Za-z0-9_-]{18,}\b/g, "[REDACTED_KEY]");
  out = out.replace(/\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b/g, "[REDACTED_TOKEN]");
  return out;
}

function runSubprocess(
  command: string,
  args: string[],
  timeoutSec: number,
  extraEnv: Record<string, string> = {},
): Promise<{ exitCode: number | null; stdout: string; stderr: string; timedOut: boolean }> {
  return new Promise((resolvePromise) => {
    const pythonExe = resolveQfPython(WORKSPACE_ROOT);
    const pyDir = pythonExe ? dirname(pythonExe) : "";
    const pyScripts = pyDir ? join(pyDir, "Scripts") : "";
    const liveTianyan = resolveLiveTianyanKey();
    const tianyanEnv: Record<string, string> = liveTianyan
      ? {
          TIANYAN_API_KEY: liveTianyan,
          TIANYAN_CONNECTION_KEY: liveTianyan,
          TIANYAN287_CONNECTION_KEY: liveTianyan,
          TIANYAN176_CONNECTION_KEY: liveTianyan,
        }
      : {};
    const liveTushare = resolveLiveTushareConfig();
    const tushareEnv: Record<string, string> = liveTushare.token
      ? {
          TUSHARE_TOKEN: liveTushare.token,
          ...(liveTushare.apiUrl !== DEFAULT_TUSHARE_API_URL ? { TUSHARE_API_URL: liveTushare.apiUrl } : {}),
        }
      : {};
    const env: NodeJS.ProcessEnv = {
      ...process.env,
      ...tianyanEnv,
      ...tushareEnv,
      PYTHONIOENCODING: "utf-8",
      PYTHONUTF8: "1",
      QF_WORKSPACE_ROOT: WORKSPACE_ROOT,
      ...extraEnv,
    };
    if (pyDir) {
      const sepChar = process.platform === "win32" ? ";" : ":";
      env.PATH = [pyDir, pyScripts, env.PATH || ""].filter(Boolean).join(sepChar);
    }

    const child = spawn(command, args, {
      cwd: WORKSPACE_ROOT,
      env,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });

    let stdout = "";
    let stderr = "";
    let timedOut = false;

    const append = (cur: string, chunk: Buffer) => {
      if (cur.length >= MAX_CMD_OUTPUT_CHARS) return cur;
      return (cur + chunk.toString("utf8")).slice(0, MAX_CMD_OUTPUT_CHARS);
    };

    child.stdout.on("data", (chunk: Buffer) => { stdout = append(stdout, chunk); });
    child.stderr.on("data", (chunk: Buffer) => { stderr = append(stderr, chunk); });

    const timer = setTimeout(() => {
      timedOut = true;
      try { child.kill("SIGTERM"); } catch {}
      setTimeout(() => { try { child.kill("SIGKILL"); } catch {} }, 1500).unref();
    }, timeoutSec * 1000);
    timer.unref();

    child.on("error", (err) => {
      clearTimeout(timer);
      resolvePromise({ exitCode: -1, stdout: scrubSecrets(stdout), stderr: scrubSecrets(err.message), timedOut: false });
    });

    child.on("close", (code) => {
      clearTimeout(timer);
      resolvePromise({
        exitCode: code,
        stdout: scrubSecrets(stdout),
        stderr: scrubSecrets(stderr),
        timedOut,
      });
    });
  });
}

const TOOLS = [
  {
    name: "workspace_info",
    description: "查看当前量融智枢工作区根目录、可用 Python 3.11 路径、数据集/技能目录状态及内置技能清单。",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
  },
  {
    name: "list_dir",
    description: "列出工作区目录中的文件夹和文件（相对路径默认根目录，已自动过滤敏感凭据文件）。",
    inputSchema: {
      type: "object",
      properties: {
        path: { type: "string", description: "相对工作区的子目录路径，留空表示根目录。" },
        maxEntries: { type: "number", description: "最多返回条目数，默认 120，上限 300。" },
      },
      additionalProperties: false,
    },
  },
  {
    name: "read_file",
    description: "读取工作区内的文本、Markdown、JSON、CSV、Python 或 YAML 文件，支持按行范围分段读取。",
    inputSchema: {
      type: "object",
      properties: {
        path: { type: "string", description: "相对工作区根目录或工作区内的文件路径。" },
        startLine: { type: "number", description: "起始行号（从 1 开始，可选）。" },
        endLine: { type: "number", description: "结束行号（含，可选）。" },
      },
      required: ["path"],
      additionalProperties: false,
    },
  },
  {
    name: "write_file",
    description: "在工作区内创建或写入报告、数据表、脚本或配置文件（自动创建父目录，严禁写入敏感凭据）。",
    inputSchema: {
      type: "object",
      properties: {
        path: { type: "string", description: "目标文件路径（必须位于工作区内，推荐写入 outputs/ 或子目录）。" },
        content: { type: "string", description: "要写入的 UTF-8 文本内容。" },
        overwrite: { type: "boolean", description: "目标已存在时是否覆盖，默认 true。" },
      },
      required: ["path", "content"],
      additionalProperties: false,
    },
  },
  {
    name: "search_files",
    description: "在工作区文本文件中按关键字快速搜索匹配行，返回文件路径、行号与摘要。",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "要搜索的关键字（不区分大小写）。" },
        subpath: { type: "string", description: "限定搜索的子目录（如 dataset/00_provenance、docs、skills），留空搜索全工作区。" },
        maxHits: { type: "number", description: "最多返回命中条数，默认 40，上限 120。" },
      },
      required: ["query"],
      additionalProperties: false,
    },
  },
  {
    name: "run_skill",
    description: "使用项目 Python 3.11 直接运行量融智枢 7 项开放标准量子金融技能或全量实验复现器（reproduce-all）。",
    inputSchema: {
      type: "object",
      properties: {
        skill: {
          type: "string",
          enum: Object.keys(SKILL_SCRIPTS),
          description: "技能标识：qf-data-panel-curator | qf-risk-graph-estimator | qf-qubo-ising-bridge | qf-qaoa-qas-compiler | qf-hardware-receipt-auditor | qf-experiment-reproducer | bocha-web-search | reproduce-all",
        },
        args: {
          type: "array",
          items: { type: "string" },
          description: "传给对应 Python 脚本的命令行参数数组（如 ['--help'] 或 ['--mode', 'fast']）。",
        },
        timeoutSeconds: { type: "number", description: "超时秒数，默认 60，上限 180。" },
      },
      required: ["skill"],
      additionalProperties: false,
    },
  },
  {
    name: "run_command",
    description: "在工作区根目录执行本地命令行或 Python 计算脚本（自动注入项目 Python 路径与最新天衍环境变量，脱敏输出，禁止读取 .env）。",
    inputSchema: {
      type: "object",
      properties: {
        command: { type: "string", description: "在工作区根目录执行的命令字符串。" },
        timeoutSeconds: { type: "number", description: "超时秒数，默认 60，上限 180。" },
      },
      required: ["command"],
      additionalProperties: false,
    },
  },
  {
    name: "tianyan_cloud",
    description: "直连中国电信天衍量子计算云平台（qc.zdxlz.com）执行只读查询：自动完成 OAuth 鉴权并读取实时量子计算机/仿真器状态清单、芯片校准拓扑配置、或按 queryIds 查询历史实验回执与 QCIS 电路（零配额消耗，永不回显密钥）。",
    inputSchema: {
      type: "object",
      properties: {
        action: {
          type: "string",
          enum: ["list_machines", "machine_config", "query_experiment", "get_circuit"],
          description: "操作类型：list_machines（查询可用量子芯片与仿真器实时状态，默认）| machine_config（下载指定芯片校准参数）| query_experiment（按 queryIds 查询实验结果）| get_circuit（按 queryIds 查询提交/编译电路）",
        },
        machine: {
          type: "string",
          description: "仅 machine_config 使用：量子计算设备名（如 tianyan-287、tianyan176、tianyan504、tianyan24），默认 tianyan-287。",
        },
        readTime: {
          type: "string",
          description: "仅 machine_config 可选：校准快照时间，格式 yyyy-MM-dd HH:mm:ss。",
        },
        queryIds: {
          type: "array",
          items: { type: "string" },
          description: "仅 query_experiment / get_circuit 使用：天衍实验 Query ID 数组（最多 50 条）。",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "tushare_data",
    description: "直连 Tushare Pro（支持设置页自定义代理网关）执行金融行情只读查询与面板导出：支持连通测试（test）、A 股标的清单（stock_basic）、股票日线（daily）、指数日线（index_daily）、交易日历（trade_cal）、任意只读接口（query）及多资产对齐面板 CSV 导出（export_panel_csv，直接落盘至 outputs/ 供量子组合技能使用）。",
    inputSchema: {
      type: "object",
      properties: {
        action: {
          type: "string",
          enum: ["test", "stock_basic", "daily", "index_daily", "trade_cal", "query", "export_panel_csv"],
          description: "操作类型：test | stock_basic | daily | index_daily | trade_cal | query | export_panel_csv",
        },
        tsCode: {
          type: "string",
          description: "单个或多个逗号分隔的证券代码（如 600519.SH 或 000300.SH）。",
        },
        tsCodes: {
          type: "array",
          items: { type: "string" },
          description: "export_panel_csv 使用：标的列表（建议 4-12 只，如 ['600519.SH','000858.SZ','601318.SH','300750.SZ','600036.SH','000333.SZ']）。",
        },
        startDate: { type: "string", description: "起始日期，格式 YYYYMMDD（如 20250101）。" },
        endDate: { type: "string", description: "结束日期，格式 YYYYMMDD（如 20261216）。" },
        exchange: { type: "string", description: "交易所代码（如 SSE、SZSE，默认 SSE）。" },
        apiName: { type: "string", description: "仅 action=query 时必填：Tushare Pro 接口名（如 daily_basic、fund_daily）。" },
        params: { type: "object", description: "仅 action=query 或扩展筛选使用：传给 Tushare 的参数对象。" },
        fields: { type: "string", description: "可选返回字段列表（逗号分隔）。" },
        limit: { type: "number", description: "返回行数上限，默认 60，上限 500。" },
        outputPath: { type: "string", description: "仅 export_panel_csv 使用：保存路径（默认 outputs/tushare_panel.csv）。" },
      },
      additionalProperties: false,
    },
  },
] as const;

const TEXT_EXTENSIONS = new Set([
  ".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml", ".toml",
  ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".css", ".html", ".svg",
  ".sh", ".ps1", ".cmd", ".bat", ".qasm", ".cqasm", ".qcis", ".tex", ".ini", ".cfg",
]);

function handleWorkspaceInfo(): string {
  const pythonExe = resolveQfPython(WORKSPACE_ROOT);
  const availableSkills = Object.entries(SKILL_SCRIPTS)
    .filter(([, scriptRel]) => existsSync(join(WORKSPACE_ROOT, scriptRel)))
    .map(([name, scriptRel]) => ({ name, script: scriptRel }));
  return JSON.stringify(
    {
      workspaceRoot: WORKSPACE_ROOT,
      mode: WORKSPACE.mode,
      pythonExe: pythonExe ?? "(未检测到本机 Python 3.11)",
      hasDataset: existsSync(join(WORKSPACE_ROOT, "dataset")),
      hasEngine: existsSync(join(WORKSPACE_ROOT, "engine", "qf_algorithm")),
      hasSkills: availableSkills.length > 0,
      tianyanKeyConfigured: Boolean(resolveLiveTianyanKey()),
      tushareConfigured: Boolean(resolveLiveTushareConfig().token),
      availableSkills,
    },
    null,
    2,
  );
}

function handleListDir(args: Record<string, unknown>): string {
  const { abs, relPosix } = resolveSafePath(typeof args.path === "string" ? args.path : "");
  const st = statSync(abs);
  if (!st.isDirectory()) throw new Error(`${relPosix || "."} 不是目录，请使用 read_file 读取。`);
  const limit = Math.min(Math.max(Number(args.maxEntries) || 120, 1), 300);
  const entries = readdirSync(abs, { withFileTypes: true });
  const rows: string[] = [];
  for (const entry of entries) {
    const childRel = relPosix ? `${relPosix}/${entry.name}` : entry.name;
    if (isForbiddenPath(childRel)) continue;
    if (entry.name === "node_modules" || entry.name === ".venv" || entry.name === "__pycache__") {
      rows.push(`[dir ] ${entry.name}/ (dependency/cache)`);
      continue;
    }
    if (entry.isDirectory()) {
      rows.push(`[dir ] ${entry.name}/`);
    } else {
      let sizeStr = "";
      try {
        const s = lstatSync(join(abs, entry.name)).size;
        sizeStr = s < 1024 ? `${s} B` : s < 1024 * 1024 ? `${(s / 1024).toFixed(1)} KB` : `${(s / 1024 / 1024).toFixed(2)} MB`;
      } catch {}
      rows.push(`[file] ${entry.name}${sizeStr ? ` (${sizeStr})` : ""}`);
    }
    if (rows.length >= limit) break;
  }
  const header = `目录：${relPosix || "."}（共显示 ${rows.length} / ${entries.length} 项）`;
  return `${header}\n${rows.join("\n") || "(空目录)"}`;
}

function handleReadFile(args: Record<string, unknown>): string {
  const { abs, relPosix } = resolveSafePath(typeof args.path === "string" ? args.path : "");
  const st = statSync(abs);
  if (st.isDirectory()) throw new Error(`${relPosix} 是目录，请使用 list_dir 查看。`);
  if (st.size > 8 * 1024 * 1024) throw new Error(`文件过大（${(st.size / 1024 / 1024).toFixed(2)} MB），请通过 Python 脚本处理。`);
  const raw = readFileSync(abs, "utf8");
  const lines = raw.split(/\r?\n/);
  const start = Math.max(1, Math.floor(Number(args.startLine) || 1));
  const end = args.endLine ? Math.min(lines.length, Math.floor(Number(args.endLine))) : Math.min(lines.length, start + 399);
  const sliced = lines.slice(start - 1, end);
  let body = sliced.map((line, i) => `${start + i}: ${line}`).join("\n");
  let truncated = false;
  if (Buffer.byteLength(body, "utf8") > MAX_READ_BYTES) {
    body = body.slice(0, MAX_READ_BYTES) + "\n…(内容超过单次 128KB 上限，已截断，请指定 startLine/endLine 分段读取)";
    truncated = true;
  }
  const header = `文件：${relPosix}（第 ${start}-${end} 行 / 共 ${lines.length} 行${truncated ? "，已截断" : ""}）`;
  return scrubSecrets(`${header}\n${body}`);
}

function handleWriteFile(args: Record<string, unknown>): string {
  const content = typeof args.content === "string" ? args.content : "";
  if (Buffer.byteLength(content, "utf8") > MAX_WRITE_BYTES) {
    throw new Error("单次写入内容不能超过 4 MB。");
  }
  const overwrite = args.overwrite !== false;
  const { abs, relPosix } = resolveSafePath(typeof args.path === "string" ? args.path : "", { allowMissing: true });
  if (!relPosix) throw new Error("请指定具体文件名而非根目录。");
  if (existsSync(abs)) {
    if (statSync(abs).isDirectory()) throw new Error(`${relPosix} 是目录，无法作为文件写入。`);
    if (!overwrite) throw new Error(`文件已存在：${relPosix}（如需覆盖请传 overwrite: true）。`);
  }
  mkdirSync(dirname(abs), { recursive: true });
  writeFileSync(abs, content, "utf8");
  return `已成功写入文件：${relPosix}（${Buffer.byteLength(content, "utf8")} 字节）`;
}

function handleSearchFiles(args: Record<string, unknown>): string {
  const query = typeof args.query === "string" ? args.query.trim() : "";
  if (!query) throw new Error("请提供非空的搜索关键字 query。");
  const { abs: startDir } = resolveSafePath(typeof args.subpath === "string" ? args.subpath : "");
  const maxHits = Math.min(Math.max(Number(args.maxHits) || 40, 1), 120);
  const needle = query.toLowerCase();
  const hits: string[] = [];
  const skipDirs = new Set([".git", "node_modules", ".venv", "__pycache__", ".runtime", "dist", "release"]);

  const stack: string[] = [startDir];
  let scannedFiles = 0;
  while (stack.length > 0 && hits.length < maxHits && scannedFiles < 3000) {
    const cur = stack.pop()!;
    let entries;
    try {
      entries = readdirSync(cur, { withFileTypes: true });
    } catch {
      continue;
    }
    for (const entry of entries) {
      if (hits.length >= maxHits) break;
      const full = join(cur, entry.name);
      const relPosix = relative(WORKSPACE_ROOT, full).split(sep).join("/");
      if (isForbiddenPath(relPosix)) continue;
      if (entry.isDirectory()) {
        if (!skipDirs.has(entry.name)) stack.push(full);
        continue;
      }
      const ext = extname(entry.name).toLowerCase();
      if (!TEXT_EXTENSIONS.has(ext) && !basename(entry.name).startsWith("README")) continue;
      scannedFiles += 1;
      try {
        const st = statSync(full);
        if (st.size > 1024 * 1024) continue;
        const text = readFileSync(full, "utf8");
        if (!text.toLowerCase().includes(needle)) continue;
        const lines = text.split(/\r?\n/);
        for (let i = 0; i < lines.length && hits.length < maxHits; i += 1) {
          if (lines[i]!.toLowerCase().includes(needle)) {
            hits.push(`${relPosix}:${i + 1}: ${lines[i]!.trim().slice(0, 180)}`);
          }
        }
      } catch {
        // Ignore unreadable file
      }
    }
  }
  if (!hits.length) return `在工作区中未找到包含「${query}」的文本匹配（已扫描 ${scannedFiles} 个文件）。`;
  return scrubSecrets(`共找到 ${hits.length} 条匹配（扫描 ${scannedFiles} 个文件）：\n${hits.join("\n")}`);
}

async function handleRunSkill(args: Record<string, unknown>): Promise<string> {
  const skill = typeof args.skill === "string" ? args.skill.trim() : "";
  const scriptRel = SKILL_SCRIPTS[skill];
  if (!scriptRel) {
    throw new Error(`未知技能：${skill}。可用技能：${Object.keys(SKILL_SCRIPTS).join(", ")}`);
  }
  const scriptPath = join(WORKSPACE_ROOT, scriptRel);
  if (!existsSync(scriptPath)) {
    throw new Error(`当前工作区未包含技能脚本 ${scriptRel}（当前工作区：${WORKSPACE_ROOT}）。`);
  }
  const pythonExe = resolveQfPython(WORKSPACE_ROOT);
  if (!pythonExe) {
    throw new Error("未检测到可用的 Python 3.11 解释器，请先安装 Miniconda 或运行 scripts/rebuild-venv.ps1。");
  }
  const cliArgs = Array.isArray(args.args) ? args.args.map((a) => String(a)) : [];
  const timeoutSec = Math.min(Math.max(Number(args.timeoutSeconds) || DEFAULT_CMD_TIMEOUT_SEC, 5), MAX_CMD_TIMEOUT_SEC);
  const res = await runSubprocess(pythonExe, ["-B", scriptPath, ...cliArgs], timeoutSec);
  const parts = [
    `技能：${skill} (${scriptRel})`,
    `Python：${pythonExe}`,
    `退出码：${res.timedOut ? "TIMEOUT" : String(res.exitCode)}`,
  ];
  if (res.stdout.trim()) parts.push(`--- STDOUT ---\n${res.stdout.trim()}`);
  if (res.stderr.trim()) parts.push(`--- STDERR ---\n${res.stderr.trim()}`);
  if (res.exitCode !== 0 && /ModuleNotFoundError/i.test(res.stderr)) {
    parts.push("提示：检测到当前 Python 环境缺少科学计算依赖，请在工作区根目录运行 .\\scripts\\rebuild-venv.ps1 恢复 .venv 环境。");
  }
  return parts.join("\n");
}

async function handleRunCommand(args: Record<string, unknown>): Promise<string> {
  const command = typeof args.command === "string" ? args.command.trim() : "";
  if (!command) throw new Error("请提供要执行的命令。");
  if (
    (/(?:^|[\s"'/\\])\.env(?:\b|$|\s|["'])/i.test(command) && !/\.env\.example/i.test(command)) ||
    /qf-(?:quantum|tushare)-credentials\.json|credentials\.(?:json|toml)/i.test(command)
  ) {
    throw new Error("安全策略禁止通过命令行读取或操作 .env 或凭据文件。");
  }
  const timeoutSec = Math.min(Math.max(Number(args.timeoutSeconds) || DEFAULT_CMD_TIMEOUT_SEC, 5), MAX_CMD_TIMEOUT_SEC);
  const shell = process.platform === "win32" ? "powershell.exe" : "/bin/sh";
  const shellArgs = process.platform === "win32" ? ["-NoProfile", "-NonInteractive", "-Command", command] : ["-lc", command];
  const res = await runSubprocess(shell, shellArgs, timeoutSec);
  const parts = [`工作目录：${WORKSPACE_ROOT}`, `退出码：${res.timedOut ? "TIMEOUT" : String(res.exitCode)}`];
  if (res.stdout.trim()) parts.push(`--- STDOUT ---\n${res.stdout.trim()}`);
  if (res.stderr.trim()) parts.push(`--- STDERR ---\n${res.stderr.trim()}`);
  return parts.join("\n");
}

async function handleTianyanCloud(args: Record<string, unknown>): Promise<string> {
  const key = resolveLiveTianyanKey();
  if (!key) {
    throw new Error("未检测到天衍连接密钥，请在「设置 → 模型与数据源 → 中电信量子云平台」填入并保存后重试。");
  }
  const action = typeof args.action === "string" && args.action.trim() ? args.action.trim() : "list_machines";
  if (action === "list_machines") {
    const result = await testTianyanConnection(key);
    if (!result.ok) throw new Error(result.message);
    return scrubSecrets(JSON.stringify(result, null, 2));
  }
  if (action === "machine_config") {
    const machine = typeof args.machine === "string" && args.machine.trim() ? args.machine.trim() : "tianyan-287";
    const readTime = typeof args.readTime === "string" && args.readTime.trim() ? args.readTime.trim() : undefined;
    const cfg = await fetchTianyanMachineConfig(key, machine, readTime);
    const summary: Record<string, unknown> = { machine, readTime: readTime ?? "latest" };
    if (cfg && typeof cfg === "object" && !Array.isArray(cfg)) {
      const rec = cfg as Record<string, unknown>;
      summary.topKeys = Object.keys(rec).slice(0, 40);
      const overview = rec.overview ?? rec.basic ?? rec.info ?? rec.qubit ?? rec.qubits;
      if (overview !== undefined) {
        summary.overview = overview;
      }
      const serialized = JSON.stringify(cfg, null, 2);
      summary.totalBytes = Buffer.byteLength(serialized, "utf8");
      summary.preview = serialized.slice(0, 12_000);
      if (serialized.length > 12_000) summary.truncated = true;
    } else {
      summary.data = cfg;
    }
    return scrubSecrets(JSON.stringify(summary, null, 2));
  }
  if (action === "query_experiment") {
    const ids = Array.isArray(args.queryIds) ? args.queryIds.map((v) => String(v)) : [];
    const data = await queryTianyanExperiments(key, ids);
    return scrubSecrets(JSON.stringify({ action, queryIds: ids, data }, null, 2).slice(0, MAX_CMD_OUTPUT_CHARS));
  }
  if (action === "get_circuit") {
    const ids = Array.isArray(args.queryIds) ? args.queryIds.map((v) => String(v)) : [];
    const data = await fetchTianyanExperimentCircuits(key, ids);
    return scrubSecrets(JSON.stringify({ action, queryIds: ids, data }, null, 2).slice(0, MAX_CMD_OUTPUT_CHARS));
  }
  throw new Error(`未知的天衍云操作：${action}（支持 list_machines | machine_config | query_experiment | get_circuit）`);
}

async function handleTushareData(args: Record<string, unknown>): Promise<string> {
  const { token, apiUrl } = resolveLiveTushareConfig();
  if (!token) {
    throw new Error("未检测到 TUSHARE_TOKEN，请在「设置 → 模型与数据源 → 金融行情数据源」填入并保存后重试。");
  }
  const action = typeof args.action === "string" && args.action.trim() ? args.action.trim() : "test";
  const limit = Math.min(Math.max(Number(args.limit) || 60, 1), 500);

  if (action === "test") {
    const res = await testTushareConnection(token, apiUrl);
    if (!res.ok) throw new Error(res.message);
    return scrubSecrets(JSON.stringify(res, null, 2));
  }

  const tsCode = typeof args.tsCode === "string" ? args.tsCode.trim() : "";
  const startDate = typeof args.startDate === "string" ? args.startDate.trim() : "";
  const endDate = typeof args.endDate === "string" ? args.endDate.trim() : "";
  const fields = typeof args.fields === "string" ? args.fields.trim() : "";

  if (action === "stock_basic") {
    const res = await callTushareApi(
      token,
      "stock_basic",
      {
        list_status: "L",
        ...(tsCode ? { ts_code: tsCode } : {}),
        limit,
      },
      fields || "ts_code,symbol,name,area,industry,market,list_date",
      apiUrl,
    );
    return scrubSecrets(JSON.stringify({ ...res, rows: res.rows.slice(0, limit) }, null, 2));
  }

  if (action === "trade_cal") {
    const exchange = typeof args.exchange === "string" && args.exchange.trim() ? args.exchange.trim() : "SSE";
    const res = await callTushareApi(
      token,
      "trade_cal",
      {
        exchange,
        ...(startDate ? { start_date: startDate } : {}),
        ...(endDate ? { end_date: endDate } : {}),
      },
      fields || "exchange,cal_date,is_open,pretrade_date",
      apiUrl,
    );
    return scrubSecrets(JSON.stringify({ ...res, rows: res.rows.slice(-limit) }, null, 2));
  }

  if (action === "daily" || action === "index_daily") {
    if (!tsCode) throw new Error(`执行 ${action} 查询时请提供 tsCode（例如 ${action === "daily" ? "600519.SH" : "000300.SH"}）。`);
    const res = await callTushareApi(
      token,
      action,
      {
        ts_code: tsCode,
        ...(startDate ? { start_date: startDate } : {}),
        ...(endDate ? { end_date: endDate } : {}),
      },
      fields || "ts_code,trade_date,open,high,low,close,pre_close,pct_chg,vol,amount",
      apiUrl,
    );
    return scrubSecrets(JSON.stringify({ ...res, rows: res.rows.slice(0, limit) }, null, 2));
  }

  if (action === "query") {
    const apiName = typeof args.apiName === "string" ? args.apiName.trim() : "";
    if (!apiName) throw new Error("action=query 时必须指定 apiName。");
    const rawParams = args.params && typeof args.params === "object" && !Array.isArray(args.params)
      ? (args.params as Record<string, unknown>)
      : {};
    const cleanParams: Record<string, string | number> = {};
    for (const [k, v] of Object.entries(rawParams)) {
      if (typeof v === "string" || typeof v === "number") cleanParams[k] = v;
    }
    const res = await callTushareApi(token, apiName, cleanParams, fields, apiUrl);
    return scrubSecrets(JSON.stringify({ ...res, rows: res.rows.slice(0, limit) }, null, 2));
  }

  if (action === "export_panel_csv") {
    const rawList = Array.isArray(args.tsCodes)
      ? args.tsCodes.map((s) => String(s).trim()).filter(Boolean)
      : tsCode
        ? tsCode.split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean)
        : [];
    const codes = [...new Set(rawList)].slice(0, 20);
    if (codes.length < 2) {
      throw new Error("export_panel_csv 至少需要 2 个标的（例如 tsCodes: ['600519.SH','000858.SZ','601318.SH','300750.SZ','600036.SH','000333.SZ']）。");
    }
    const byDate = new Map<string, Map<string, number>>();
    for (const code of codes) {
      const table = await callTushareApi(
        token,
        "daily",
        {
          ts_code: code,
          ...(startDate ? { start_date: startDate } : {}),
          ...(endDate ? { end_date: endDate } : {}),
        },
        "ts_code,trade_date,close",
        apiUrl,
      );
      for (const row of table.rows) {
        const d = String(row.trade_date ?? "").trim();
        const close = Number(row.close);
        if (!d || !Number.isFinite(close) || close <= 0) continue;
        let bucket = byDate.get(d);
        if (!bucket) {
          bucket = new Map<string, number>();
          byDate.set(d, bucket);
        }
        bucket.set(code, close);
      }
    }
    const alignedDates = [...byDate.entries()]
      .filter(([, bucket]) => codes.every((c) => bucket.has(c)))
      .map(([d]) => d)
      .sort();
    if (alignedDates.length < 5) {
      throw new Error(`对齐后的共同交易日不足（仅 ${alignedDates.length} 天），请扩大 startDate/endDate 范围或核对标的代码。`);
    }
    const outRel = typeof args.outputPath === "string" && args.outputPath.trim()
      ? args.outputPath.trim()
      : "outputs/tushare_returns_panel.csv";
    const { abs, relPosix } = resolveSafePath(outRel, { allowMissing: true });
    mkdirSync(dirname(abs), { recursive: true });
    const header = ["trade_date", ...codes].join(",");
    const csvLines = [header];
    for (let i = 1; i < alignedDates.length; i += 1) {
      const prev = byDate.get(alignedDates[i - 1]!)!;
      const cur = byDate.get(alignedDates[i]!)!;
      const vals = codes.map((c) => ((cur.get(c)! - prev.get(c)!) / prev.get(c)!).toFixed(8));
      csvLines.push([alignedDates[i]!, ...vals].join(","));
    }
    writeFileSync(abs, `${csvLines.join("\n")}\n`, "utf8");
    return scrubSecrets(
      JSON.stringify(
        {
          ok: true,
          outputPath: relPosix,
          codes,
          alignedTradingDays: alignedDates.length,
          returnRows: csvLines.length - 1,
          dateRange: [alignedDates[0], alignedDates[alignedDates.length - 1]],
          hint: "已生成对齐日收益率面板 CSV，可直接传入 qf-data-panel-curator from-csv 构建量子组合面板。",
        },
        null,
        2,
      ),
    );
  }

  throw new Error(`未知的 Tushare 操作：${action}`);
}

function send(frame: unknown): void {
  process.stdout.write(`${JSON.stringify(frame)}\n`);
}

async function handleToolCall(name: string, args: Record<string, unknown>): Promise<{ content: Array<{ type: "text"; text: string }>; isError?: true }> {
  try {
    let text: string;
    switch (name) {
      case "workspace_info":
        text = handleWorkspaceInfo();
        break;
      case "list_dir":
        text = handleListDir(args);
        break;
      case "read_file":
        text = handleReadFile(args);
        break;
      case "write_file":
        text = handleWriteFile(args);
        break;
      case "search_files":
        text = handleSearchFiles(args);
        break;
      case "run_skill":
        text = await handleRunSkill(args);
        break;
      case "run_command":
        text = await handleRunCommand(args);
        break;
      case "tianyan_cloud":
        text = await handleTianyanCloud(args);
        break;
      case "tushare_data":
        text = await handleTushareData(args);
        break;
      default:
        return { content: [{ type: "text", text: `未知工具：${name}` }], isError: true };
    }
    return { content: [{ type: "text", text }] };
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    return { content: [{ type: "text", text: scrubSecrets(message) }], isError: true };
  }
}

const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
rl.on("line", (line) => {
  const trimmed = line.trim();
  if (!trimmed) return;
  let req: { id?: number | string; method?: string; params?: Record<string, unknown> };
  try {
    req = JSON.parse(trimmed) as typeof req;
  } catch {
    return;
  }
  const { id, method, params } = req;
  if (!method) return;
  if (method === "notifications/initialized" || method === "notifications/cancelled") return;
  if (id === undefined) return;

  if (method === "initialize") {
    send({
      jsonrpc: "2.0",
      id,
      result: {
        protocolVersion: PROTOCOL_VERSION,
        capabilities: { tools: {} },
        serverInfo: { name: "qf-workspace", version: "2.1.0" },
      },
    });
    return;
  }
  if (method === "tools/list") {
    send({ jsonrpc: "2.0", id, result: { tools: TOOLS } });
    return;
  }
  if (method === "tools/call") {
    const toolName = typeof params?.name === "string" ? params.name : "";
    const toolArgs = params?.arguments && typeof params.arguments === "object" && !Array.isArray(params.arguments)
      ? (params.arguments as Record<string, unknown>)
      : {};
    void handleToolCall(toolName, toolArgs).then((result) => {
      send({ jsonrpc: "2.0", id, result });
    });
    return;
  }
  send({ jsonrpc: "2.0", id, error: { code: -32601, message: `Method not found: ${method}` } });
});
