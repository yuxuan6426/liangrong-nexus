export type QfToolStage = "quantum" | "data" | "compute" | "workspace" | "browser" | "collab";

export interface QfToolMeta {
  stage: QfToolStage;
  runningLabel: string;
  doneLabel: string;
  shortTag: string;
  paramHint?: string;
}

const SKILL_LABELS: Readonly<Record<string, { running: string; done: string; stage: QfToolStage; tag: string }>> = {
  "qf-data-panel-curator": {
    running: "正在清洗并校验多资产行情面板",
    done: "金融行情面板清洗与校验",
    stage: "data",
    tag: "行情面板",
  },
  "qf-risk-graph-estimator": {
    running: "正在构建资产协方差与风险图（Risk Graph）",
    done: "资产风险图（Risk Graph）估计",
    stage: "compute",
    tag: "风险图估计",
  },
  "qf-qubo-ising-bridge": {
    running: "正在执行 QUBO-Ising 哈密顿量映射",
    done: "QUBO-Ising 哈密顿量映射",
    stage: "quantum",
    tag: "QUBO-Ising 映射",
  },
  "qf-qaoa-qas-compiler": {
    running: "正在编译自适应 QAOA 量子线路与架构评估",
    done: "自适应 QAOA 量子线路编译",
    stage: "quantum",
    tag: "QAOA 线路编译",
  },
  "qf-hardware-receipt-auditor": {
    running: "正在审计天衍-287 真机回执与 TV 误差谱系",
    done: "天衍-287 真机回执统计审计",
    stage: "quantum",
    tag: "真机回执审计",
  },
  "qf-experiment-reproducer": {
    running: "正在执行确定性实验复现验证",
    done: "零 Token 实验复现验证",
    stage: "compute",
    tag: "实验复现",
  },
  "bocha-web-search": {
    running: "正在通过博查检索公开财经与科研资料",
    done: "博查公开情报检索",
    stage: "data",
    tag: "博查检索",
  },
  "reproduce-all": {
    running: "正在运行 8 道零 Token 全量实验复现门禁",
    done: "8 道全量实验复现门禁",
    stage: "compute",
    tag: "全量复现门禁",
  },
};

function parseInput(raw: string | undefined): Record<string, unknown> {
  if (!raw) return {};
  const trimmed = raw.trim();
  if (!trimmed.startsWith("{")) return {};
  try {
    const parsed = JSON.parse(trimmed);
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : {};
  } catch {
    return {};
  }
}

function shortPath(raw: unknown): string | undefined {
  if (typeof raw !== "string") return undefined;
  const cleaned = raw.trim().replace(/\\/g, "/");
  if (!cleaned || cleaned === ".") return undefined;
  const parts = cleaned.split("/").filter(Boolean);
  if (parts.length <= 2) return cleaned;
  return `${parts[0]}/…/${parts[parts.length - 1]}`;
}

function clip(text: string, max = 46): string {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat;
}

export function normalizeQfToolKey(rawName: string): string | null {
  const name = rawName.trim();
  const mcpMatch = /^mcp__qf__([a-z0-9_]+)$/i.exec(name);
  if (mcpMatch) return mcpMatch[1]!.toLowerCase();
  const directMatch = /^qf_([a-z0-9_]+)$/i.exec(name);
  if (directMatch) return directMatch[1]!.toLowerCase();
  if (/^(?:mcp__browser__|browser[_:])?restart_browser$/i.test(name)) return "browser:restart";
  const browserMcp = /^(?:(?:mcp__browser__|browser[_:])?(?:agent_browser_|browser_)|mcp__browser__|browser:)([a-z0-9_]+)$/i.exec(name);
  if (browserMcp) return `browser:${browserMcp[1]!.toLowerCase()}`;
  return null;
}

function describeBrowserTool(action: string, input: Record<string, unknown>): QfToolMeta {
  const url = typeof input.url === "string" && input.url.trim() ? clip(input.url.trim(), 44) : undefined;
  const target =
    (typeof input.selector === "string" && input.selector.trim() ? clip(input.selector.trim(), 32) : undefined) ||
    (typeof input.ref === "string" && input.ref.trim() ? `#${input.ref.trim()}` : undefined) ||
    (typeof input.text === "string" && input.text.trim() ? clip(input.text.trim(), 28) : undefined);

  if (["status", "info", "get_url", "url"].includes(action)) {
    return {
      stage: "browser",
      runningLabel: "内置浏览器正在检查运行状态",
      doneLabel: "内置浏览器 · 查看运行状态",
      shortTag: "状态检查",
    };
  }
  if (["restart", "reset"].includes(action)) {
    return {
      stage: "browser",
      runningLabel: "内置浏览器正在重启会话进程",
      doneLabel: "内置浏览器 · 重启浏览器",
      shortTag: "重启会话",
    };
  }
  if (["open", "goto", "navigate", "visit"].includes(action)) {
    return {
      stage: "browser",
      runningLabel: url ? `内置浏览器正在访问 · ${url}` : "内置浏览器正在打开目标网页",
      doneLabel: "内置浏览器 · 打开目标页面",
      shortTag: "内置浏览器",
      paramHint: url,
    };
  }
  if (["snapshot", "aria_snapshot", "read", "content", "get_text", "extract"].includes(action)) {
    return {
      stage: "browser",
      runningLabel: "内置浏览器正在采集页面结构与快照",
      doneLabel: "内置浏览器 · 采集页面快照",
      shortTag: "页面快照",
      paramHint: url ?? target,
    };
  }
  if (["click", "tap", "dblclick"].includes(action)) {
    return {
      stage: "browser",
      runningLabel: target ? `内置浏览器正在点击 · ${target}` : "内置浏览器正在点击页面元素",
      doneLabel: "内置浏览器 · 点击页面元素",
      shortTag: "页面点击",
      paramHint: target,
    };
  }
  if (["fill", "type", "input", "select", "select_option", "press", "press_key"].includes(action)) {
    return {
      stage: "browser",
      runningLabel: target ? `内置浏览器正在输入 · ${target}` : "内置浏览器正在填写表单",
      doneLabel: "内置浏览器 · 填写表单与输入",
      shortTag: "表单输入",
      paramHint: target,
    };
  }
  if (["screenshot", "capture", "pdf"].includes(action)) {
    return {
      stage: "browser",
      runningLabel: "内置浏览器正在截取页面视图",
      doneLabel: "内置浏览器 · 截取页面画面",
      shortTag: "页面截图",
      paramHint: url,
    };
  }
  if (["eval", "evaluate", "script"].includes(action)) {
    return {
      stage: "browser",
      runningLabel: "内置浏览器正在执行页面脚本提取",
      doneLabel: "内置浏览器 · 执行页面脚本",
      shortTag: "页面脚本",
    };
  }
  if (["scroll", "back", "forward", "reload", "wait", "wait_for"].includes(action)) {
    return {
      stage: "browser",
      runningLabel: "内置浏览器正在等待或切换页面视图",
      doneLabel: "内置浏览器 · 页面导航与滚动",
      shortTag: "页面导航",
      paramHint: target,
    };
  }
  if (["close", "close_tab", "tabs", "new_tab", "switch_tab"].includes(action)) {
    return {
      stage: "browser",
      runningLabel: "内置浏览器正在管理标签页",
      doneLabel: "内置浏览器 · 管理标签页",
      shortTag: "标签页",
    };
  }
  return {
    stage: "browser",
    runningLabel: `内置浏览器正在执行操作 · ${action}`,
    doneLabel: `内置浏览器 · ${action}`,
    shortTag: "内置浏览器",
    paramHint: url ?? target,
  };
}

export function describeQfTool(rawName: string, rawInput?: string): QfToolMeta | null {
  const key = normalizeQfToolKey(rawName);
  if (!key) return null;
  const input = parseInput(rawInput);
  if (key.startsWith("browser:")) {
    return describeBrowserTool(key.slice("browser:".length), input);
  }

  switch (key) {
    case "workspace_info":
      return {
        stage: "workspace",
        runningLabel: "正在检视工作区、算力引擎与凭据就绪态",
        doneLabel: "检视工作区与算力环境",
        shortTag: "环境检视",
      };

    case "list_dir": {
      const target = shortPath(input.path) ?? "工作区根目录";
      return {
        stage: "workspace",
        runningLabel: `正在扫描工作区目录 · ${target}`,
        doneLabel: "扫描工作区目录",
        shortTag: "目录扫描",
        paramHint: target,
      };
    }

    case "read_file": {
      const target = shortPath(input.path);
      const range =
        typeof input.startLine === "number" || typeof input.endLine === "number"
          ? `L${input.startLine ?? 1}-${input.endLine ?? "end"}`
          : "";
      const hint = [target, range].filter(Boolean).join(" · ") || undefined;
      return {
        stage: "workspace",
        runningLabel: target ? `正在读取谱系文档 · ${target}` : "正在读取工作区文档",
        doneLabel: "读取工作区文档",
        shortTag: "文档读取",
        paramHint: hint,
      };
    }

    case "write_file": {
      const target = shortPath(input.path);
      return {
        stage: "workspace",
        runningLabel: target ? `正在写入量化产物 · ${target}` : "正在写入工作区分析产物",
        doneLabel: "写入量化分析产物",
        shortTag: "产物落盘",
        paramHint: target,
      };
    }

    case "search_files": {
      const query = typeof input.query === "string" && input.query.trim() ? clip(input.query, 28) : undefined;
      const subpath = shortPath(input.subpath);
      const hint = [query ? `「${query}」` : undefined, subpath].filter(Boolean).join(" · ") || undefined;
      return {
        stage: "workspace",
        runningLabel: query ? `正在检索工作区证据 · 「${query}」` : "正在检索工作区文本与数据证据",
        doneLabel: "检索工作区证据",
        shortTag: "证据检索",
        paramHint: hint,
      };
    }

    case "tianyan_cloud": {
      const action = typeof input.action === "string" ? input.action.trim() : "list_machines";
      if (action === "machine_config") {
        const machine = typeof input.machine === "string" && input.machine.trim() ? input.machine.trim() : "tianyan-287";
        return {
          stage: "quantum",
          runningLabel: `正在下载天衍芯片实时校准快照 · ${machine}`,
          doneLabel: "读取天衍芯片校准快照",
          shortTag: "天衍芯片校准",
          paramHint: `machine=${machine}`,
        };
      }
      if (action === "query_experiment") {
        const ids = Array.isArray(input.queryIds) ? input.queryIds.map(String) : [];
        return {
          stage: "quantum",
          runningLabel: "正在查询天衍量子云实验执行回执",
          doneLabel: "查询天衍实验回执",
          shortTag: "天衍实验回执",
          paramHint: ids.length ? `queryIds=${ids.length}条` : undefined,
        };
      }
      if (action === "get_circuit") {
        const ids = Array.isArray(input.queryIds) ? input.queryIds.map(String) : [];
        return {
          stage: "quantum",
          runningLabel: "正在提取天衍 QCIS 编译量子线路",
          doneLabel: "提取天衍 QCIS 编译线路",
          shortTag: "QCIS 线路提取",
          paramHint: ids.length ? `queryIds=${ids.length}条` : undefined,
        };
      }
      return {
        stage: "quantum",
        runningLabel: "正在直连天衍量子云平台 · 探测在线量子算力",
        doneLabel: "直连天衍量子云 · 探测在线算力",
        shortTag: "天衍量子云",
        paramHint: "qc.zdxlz.com · list_machines",
      };
    }

    case "tushare_data": {
      const action = typeof input.action === "string" ? input.action.trim() : "test";
      const tsCode = typeof input.tsCode === "string" && input.tsCode.trim() ? input.tsCode.trim() : undefined;
      const codes = Array.isArray(input.tsCodes) ? input.tsCodes.map(String).filter(Boolean) : [];
      const range =
        typeof input.startDate === "string" || typeof input.endDate === "string"
          ? `${input.startDate ?? ""}~${input.endDate ?? ""}`
          : undefined;
      if (action === "export_panel_csv") {
        const out = shortPath(input.outputPath) ?? "outputs/tushare_returns_panel.csv";
        return {
          stage: "data",
          runningLabel: `正在拉取 Tushare 多资产行情并生成面板 CSV`,
          doneLabel: "构建 Tushare 对齐收益率面板",
          shortTag: "Tushare 面板导出",
          paramHint: [codes.length ? `${codes.length}只标的` : tsCode, out].filter(Boolean).join(" → "),
        };
      }
      if (action === "daily") {
        return {
          stage: "data",
          runningLabel: `正在拉取 Tushare A 股日线行情${tsCode ? ` · ${tsCode}` : ""}`,
          doneLabel: "拉取 Tushare 股票日线行情",
          shortTag: "Tushare 日线",
          paramHint: [tsCode, range].filter(Boolean).join(" · ") || undefined,
        };
      }
      if (action === "index_daily") {
        return {
          stage: "data",
          runningLabel: `正在拉取 Tushare 指数行情${tsCode ? ` · ${tsCode}` : ""}`,
          doneLabel: "拉取 Tushare 指数日线行情",
          shortTag: "Tushare 指数",
          paramHint: [tsCode, range].filter(Boolean).join(" · ") || undefined,
        };
      }
      if (action === "stock_basic") {
        return {
          stage: "data",
          runningLabel: "正在拉取 Tushare A 股标的清单",
          doneLabel: "拉取 Tushare 标的清单",
          shortTag: "Tushare 标的",
          paramHint: tsCode ?? "stock_basic",
        };
      }
      if (action === "trade_cal") {
        return {
          stage: "data",
          runningLabel: "正在核验 Tushare 交易所交易日历",
          doneLabel: "核验 Tushare 交易日历",
          shortTag: "Tushare 交易日历",
          paramHint: [typeof input.exchange === "string" ? input.exchange : "SSE", range].filter(Boolean).join(" · "),
        };
      }
      if (action === "query") {
        const apiName = typeof input.apiName === "string" ? input.apiName.trim() : "custom";
        return {
          stage: "data",
          runningLabel: `正在调用 Tushare Pro 数据接口 · ${apiName}`,
          doneLabel: `调用 Tushare Pro · ${apiName}`,
          shortTag: `Tushare ${apiName}`,
          paramHint: apiName,
        };
      }
      return {
        stage: "data",
        runningLabel: "正在验真 Tushare Pro 行情数据源连通性",
        doneLabel: "验证 Tushare Pro 行情连通性",
        shortTag: "Tushare 连通测试",
        paramHint: "api.tushare.pro",
      };
    }

    case "run_skill": {
      const skill = typeof input.skill === "string" ? input.skill.trim() : "";
      const args = Array.isArray(input.args) ? input.args.map(String).join(" ") : "";
      const spec = SKILL_LABELS[skill];
      if (spec) {
        return {
          stage: spec.stage,
          runningLabel: spec.running,
          doneLabel: spec.done,
          shortTag: spec.tag,
          paramHint: [skill, args ? clip(args, 26) : ""].filter(Boolean).join(" "),
        };
      }
      return {
        stage: "compute",
        runningLabel: skill ? `正在运行量子金融技能 · ${skill}` : "正在运行量子金融分析技能",
        doneLabel: skill ? `运行技能 · ${skill}` : "运行量子金融技能",
        shortTag: skill || "量子金融技能",
        paramHint: [skill, args ? clip(args, 26) : ""].filter(Boolean).join(" ") || undefined,
      };
    }

    case "run_command": {
      const cmd = typeof input.command === "string" ? clip(input.command, 44) : undefined;
      return {
        stage: "compute",
        runningLabel: "正在执行确定性定量计算脚本",
        doneLabel: "执行确定性定量计算",
        shortTag: "定量计算",
        paramHint: cmd,
      };
    }

    default:
      return null;
  }
}

export function extractOutputSnippet(rawOutput: string | undefined): string | undefined {
  if (!rawOutput) return undefined;
  let text = rawOutput.trim();
  if (!text) return undefined;
  try {
    const parsed = JSON.parse(text) as { result?: unknown; error?: unknown };
    if (typeof parsed.result === "string") text = parsed.result;
    else if (parsed.result !== undefined) text = JSON.stringify(parsed.result, null, 2);
    else if (typeof parsed.error === "string") text = parsed.error;
  } catch {
    // Plain text output
  }
  const clean = text.trim();
  if (!clean) return undefined;
  return clean.length > 900 ? `${clean.slice(0, 900)}\n…` : clean;
}
