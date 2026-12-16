/**
 * 中国电信天衍量子计算云平台 (qc.zdxlz.com) 轻量原生只读客户端
 *
 * 与 cqlib.TianYanPlatform 遵循完全一致的 OAuth openId -> access_token 鉴权流程，
 * 零外部依赖，支持 Web 端与独立桌面端实时查询机器状态、校准拓扑及实验回执，且永不回显密钥或令牌。
 */

const TIANYAN_ORIGIN = "https://qc.zdxlz.com";
const LOGIN_PATH = "/qccp-auth/oauth2/sdk/opnId";
const MACHINE_LIST_PATH = "/qccp-quantum/sdk/quantumComputer/list";
const DOWNLOAD_CONFIG_PATH = "/qccp-quantum/sdk/experiment/download/config";
const QUERY_EXP_PATH = "/qccp-quantum/sdk/experiment/result/find";
const GET_EXP_CIRCUIT_PATH = "/qccp-quantum/sdk/experiment/getQcis/by/taskIds";

const DEFAULT_TIMEOUT_MS = 20_000;

const STATUS_MAP: Readonly<Record<number, { code: string; label: string }>> = {
  0: { code: "running", label: "运行中" },
  1: { code: "calibration", label: "校准中" },
  2: { code: "under_maintenance", label: "维护中" },
  3: { code: "offline", label: "已离线" },
};

const TOLL_MAP: Readonly<Record<number, { code: string; label: string }>> = {
  1: { code: "free", label: "免费" },
  2: { code: "paid", label: "付费" },
};

export interface TianyanMachineInfo {
  id: string;
  machineName: string;
  status: string;
  statusLabel: string;
  billing: string;
  billingLabel: string;
  qubits?: number;
  description?: string;
}

export interface TianyanConnectivityResult {
  ok: boolean;
  message: string;
  endpoint: string;
  checkedAt: string;
  totalMachines: number;
  runningCount: number;
  calibratingCount: number;
  machines: TianyanMachineInfo[];
}

interface TianyanApiEnvelope<T = unknown> {
  code?: number;
  msg?: string;
  data?: T;
}

function parsePlatformMessage(rawMsg: unknown): string {
  if (typeof rawMsg !== "string" || !rawMsg.trim()) return "平台返回未知错误";
  const trimmed = rawMsg.trim();
  if (trimmed.startsWith("{")) {
    try {
      const parsed = JSON.parse(trimmed) as { CN?: string; EN?: string };
      if (typeof parsed.CN === "string" && parsed.CN.trim()) return parsed.CN.trim();
      if (typeof parsed.EN === "string" && parsed.EN.trim()) return parsed.EN.trim();
    } catch {
      // Fall through to raw string
    }
  }
  return trimmed;
}

async function fetchJsonWithTimeout<T>(
  url: string,
  init: RequestInit,
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<{ status: number; body: TianyanApiEnvelope<T> }> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, { ...init, signal: controller.signal });
    const text = await res.text();
    let body: TianyanApiEnvelope<T> = {};
    try {
      body = (text ? JSON.parse(text) : {}) as TianyanApiEnvelope<T>;
    } catch {
      throw new Error(`天衍云平台返回非 JSON 响应（HTTP ${res.status}）`);
    }
    return { status: res.status, body };
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") {
      throw new Error(`连接天衍量子云平台超时（>${Math.round(timeoutMs / 1000)}s），请检查网络连接。`);
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

export async function loginTianyan(loginKey: string, timeoutMs = DEFAULT_TIMEOUT_MS): Promise<string> {
  const cleaned = loginKey.trim();
  if (!cleaned) {
    throw new Error("尚未配置天衍连接密钥，请在「设置 → 模型与数据源 → 中电信量子云平台」中填入并保存。");
  }
  const form = new URLSearchParams({
    grant_type: "openId",
    openId: cleaned,
    account_type: "member",
  });
  const { status, body } = await fetchJsonWithTimeout<{ access_token?: string }>(
    `${TIANYAN_ORIGIN}${LOGIN_PATH}`,
    {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: form.toString(),
    },
    timeoutMs,
  );
  if (status !== 200) {
    throw new Error(`天衍云平台登录接口异常（HTTP ${status}）：${parsePlatformMessage(body.msg)}`);
  }
  if (body.code !== 0 || !body.data?.access_token) {
    throw new Error(`天衍连接密钥鉴权失败：${parsePlatformMessage(body.msg)}`);
  }
  return body.data.access_token;
}

async function tianyanRequest<T>(
  accessToken: string,
  path: string,
  opts: { method?: "GET" | "POST"; jsonBody?: unknown; query?: Record<string, string | undefined>; timeoutMs?: number } = {},
): Promise<T> {
  const url = new URL(`${TIANYAN_ORIGIN}${path}`);
  if (opts.query) {
    for (const [k, v] of Object.entries(opts.query)) {
      if (v !== undefined && v !== "") url.searchParams.set(k, v);
    }
  }
  const method = opts.method ?? "GET";
  const headers: Record<string, string> = {
    basicToken: accessToken,
    Authorization: `Bearer ${accessToken}`,
  };
  let bodyStr: string | undefined;
  if (opts.jsonBody !== undefined) {
    headers["content-type"] = "application/json";
    bodyStr = JSON.stringify(opts.jsonBody);
  }
  const { status, body } = await fetchJsonWithTimeout<T>(
    url.toString(),
    { method, headers, ...(bodyStr !== undefined ? { body: bodyStr } : {}) },
    opts.timeoutMs ?? DEFAULT_TIMEOUT_MS,
  );
  if (status !== 200) {
    throw new Error(`天衍云接口请求失败（HTTP ${status}）：${parsePlatformMessage(body.msg)}`);
  }
  if (body.code !== 0) {
    throw new Error(`天衍云接口返回业务错误（code=${String(body.code ?? "?")}）：${parsePlatformMessage(body.msg)}`);
  }
  return body.data as T;
}

function normalizeMachines(raw: unknown): TianyanMachineInfo[] {
  if (!Array.isArray(raw)) return [];
  const out: TianyanMachineInfo[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const rec = item as Record<string, unknown>;
    const machineName = String(rec.code ?? rec.machineName ?? rec.name ?? "").trim();
    if (!machineName) continue;
    const statusNum = typeof rec.status === "number" ? rec.status : Number(rec.status);
    const statusInfo = STATUS_MAP[statusNum] ?? { code: "unknown", label: "未知状态" };
    const tollNum = typeof rec.isToll === "number" ? rec.isToll : Number(rec.isToll);
    const tollInfo = TOLL_MAP[tollNum] ?? { code: "unknown", label: "未标明" };
    const qubitRaw = rec.qubitNum ?? rec.qubits ?? rec.bitNum;
    const qubits = typeof qubitRaw === "number" && Number.isFinite(qubitRaw) ? qubitRaw : undefined;
    const desc = typeof rec.description === "string" && rec.description.trim() ? rec.description.trim() : undefined;
    out.push({
      id: String(rec.id ?? ""),
      machineName,
      status: statusInfo.code,
      statusLabel: statusInfo.label,
      billing: tollInfo.code,
      billingLabel: tollInfo.label,
      ...(qubits !== undefined ? { qubits } : {}),
      ...(desc ? { description: desc } : {}),
    });
  }
  return out;
}

export async function testTianyanConnection(loginKey: string, timeoutMs = DEFAULT_TIMEOUT_MS): Promise<TianyanConnectivityResult> {
  const checkedAt = new Date().toISOString();
  try {
    const token = await loginTianyan(loginKey, timeoutMs);
    const rawList = await tianyanRequest<unknown>(token, MACHINE_LIST_PATH, { method: "GET", timeoutMs });
    const machines = normalizeMachines(rawList);
    const runningCount = machines.filter((m) => m.status === "running").length;
    const calibratingCount = machines.filter((m) => m.status === "calibration").length;
    const highlight = machines
      .filter((m) => /tianyan-?287|tianyan504|tianyan176|tianyan_sw/i.test(m.machineName))
      .slice(0, 4)
      .map((m) => `${m.machineName}(${m.statusLabel})`)
      .join("、");
    return {
      ok: true,
      message: `连接成功 · 共获取到 ${machines.length} 台量子计算资源（运行中 ${runningCount} 台${calibratingCount ? `，校准中 ${calibratingCount} 台` : ""}${highlight ? `；含 ${highlight}` : ""}）`,
      endpoint: TIANYAN_ORIGIN,
      checkedAt,
      totalMachines: machines.length,
      runningCount,
      calibratingCount,
      machines,
    };
  } catch (err) {
    return {
      ok: false,
      message: err instanceof Error ? err.message : String(err),
      endpoint: TIANYAN_ORIGIN,
      checkedAt,
      totalMachines: 0,
      runningCount: 0,
      calibratingCount: 0,
      machines: [],
    };
  }
}

export async function fetchTianyanMachineConfig(
  loginKey: string,
  machine: string,
  readTime?: string,
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<unknown> {
  const safeMachine = machine.trim();
  if (!/^[a-zA-Z0-9_-]+$/.test(safeMachine)) {
    throw new Error(`无效的量子机器名称：${safeMachine}`);
  }
  const token = await loginTianyan(loginKey, timeoutMs);
  const raw = await tianyanRequest<unknown>(token, `${DOWNLOAD_CONFIG_PATH}/${encodeURIComponent(safeMachine)}`, {
    method: "GET",
    query: readTime ? { readTime: readTime.trim() } : undefined,
    timeoutMs,
  });
  if (typeof raw === "string") {
    try {
      return JSON.parse(raw);
    } catch {
      return raw;
    }
  }
  return raw;
}

export async function queryTianyanExperiments(
  loginKey: string,
  queryIds: string[],
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<unknown> {
  const cleaned = queryIds.map((id) => id.trim()).filter(Boolean).slice(0, 50);
  if (!cleaned.length) throw new Error("请至少提供一个实验 queryId。");
  const token = await loginTianyan(loginKey, timeoutMs);
  const data = await tianyanRequest<{ experimentResultModelList?: unknown }>(token, QUERY_EXP_PATH, {
    method: "POST",
    jsonBody: { query_ids: cleaned },
    timeoutMs,
  });
  return data?.experimentResultModelList ?? data;
}

export async function fetchTianyanExperimentCircuits(
  loginKey: string,
  queryIds: string[],
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<unknown> {
  const cleaned = queryIds.map((id) => id.trim()).filter(Boolean).slice(0, 50);
  if (!cleaned.length) throw new Error("请至少提供一个实验 queryId。");
  const token = await loginTianyan(loginKey, timeoutMs);
  return tianyanRequest<unknown>(token, GET_EXP_CIRCUIT_PATH, {
    method: "POST",
    jsonBody: { query_ids: cleaned },
    timeoutMs,
  });
}
