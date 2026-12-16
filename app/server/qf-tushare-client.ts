/**
 * Tushare Pro (api.tushare.pro) 零依赖原生金融行情只读客户端
 *
 * 支持官方接口及可选自定义网关 URL，提供连通性验真、标准行情接口查询及
 * 面向 qf-data-panel-curator 的多资产日线面板 CSV 导出，永不回显 Token 明文。
 */

export const DEFAULT_TUSHARE_API_URL = "https://api.tushare.pro";
const DEFAULT_TIMEOUT_MS = 20_000;

interface TushareEnvelope {
  request_id?: string;
  code?: number;
  msg?: string | null;
  data?: {
    fields?: string[];
    items?: unknown[][];
    has_more?: boolean;
  } | null;
}

export interface TushareTableResult {
  apiName: string;
  endpoint: string;
  fields: string[];
  rows: Array<Record<string, unknown>>;
  totalReturned: number;
  hasMore: boolean;
}

export interface TushareConnectivityResult {
  ok: boolean;
  message: string;
  endpoint: string;
  checkedAt: string;
  sampleApi?: string;
  sampleCount: number;
  samplePreview: Array<Record<string, unknown>>;
}

export function normalizeTushareUrl(rawUrl?: string): string {
  const trimmed = (rawUrl ?? "").trim();
  if (!trimmed) return DEFAULT_TUSHARE_API_URL;
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new Error("Tushare 接口地址格式无效，请填写完整的 http:// 或 https:// 地址。");
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("Tushare 接口地址仅支持 http 或 https 协议。");
  }
  return parsed.toString().replace(/\/+$/, "");
}

function formatTushareError(code: unknown, msg: unknown): string {
  const num = typeof code === "number" ? code : Number(code);
  const raw = typeof msg === "string" ? msg.trim() : "";
  if (num === 40101 || /token.*(?:无效|错误|过期|invalid)/i.test(raw)) {
    return `Tushare Token 鉴权失败（code=${String(code)}）：请核对 Token 是否复制完整或已失效。`;
  }
  if (num === 40203 || /积分|权限/i.test(raw)) {
    return `当前 Tushare 账号积分或接口权限不足（code=${String(code)}）：${raw || "请检查接口所需积分"}`;
  }
  return `Tushare 接口返回错误（code=${String(code ?? "?")}）：${raw || "未知错误"}`;
}

export async function callTushareApi(
  token: string,
  apiName: string,
  params: Record<string, string | number> = {},
  fields = "",
  rawApiUrl?: string,
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<TushareTableResult> {
  const cleanedToken = token.trim();
  if (!cleanedToken) {
    throw new Error("尚未配置 TUSHARE_TOKEN，请在「设置 → 模型与数据源 → 金融行情数据源」填入并保存。");
  }
  const safeApi = apiName.trim();
  if (!/^[a-zA-Z0-9_]+$/.test(safeApi)) {
    throw new Error(`无效的 Tushare 接口名称：${safeApi}`);
  }
  const endpoint = normalizeTushareUrl(rawApiUrl);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(endpoint, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        api_name: safeApi,
        token: cleanedToken,
        params,
        fields: fields.trim(),
      }),
      signal: controller.signal,
    });
    const text = await res.text();
    let body: TushareEnvelope = {};
    try {
      body = (text ? JSON.parse(text) : {}) as TushareEnvelope;
    } catch {
      throw new Error(`Tushare 网关返回非 JSON 响应（HTTP ${res.status}）`);
    }
    if (!res.ok) {
      throw new Error(`Tushare 请求失败（HTTP ${res.status}）：${body.msg ?? text.slice(0, 160)}`);
    }
    if (body.code !== 0) {
      throw new Error(formatTushareError(body.code, body.msg));
    }
    const colNames = Array.isArray(body.data?.fields) ? body.data!.fields : [];
    const items = Array.isArray(body.data?.items) ? body.data!.items : [];
    const rows: Array<Record<string, unknown>> = items.map((item) => {
      const rec: Record<string, unknown> = {};
      for (let i = 0; i < colNames.length; i += 1) {
        rec[colNames[i]!] = Array.isArray(item) ? item[i] : undefined;
      }
      return rec;
    });
    return {
      apiName: safeApi,
      endpoint,
      fields: colNames,
      rows,
      totalReturned: rows.length,
      hasMore: Boolean(body.data?.has_more),
    };
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") {
      throw new Error(`连接 Tushare 接口超时（>${Math.round(timeoutMs / 1000)}s），请检查网络或代理网关地址。`);
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

function formatYmd(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}${m}${d}`;
}

export async function testTushareConnection(
  token: string,
  rawApiUrl?: string,
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<TushareConnectivityResult> {
  const checkedAt = new Date().toISOString();
  let endpoint = DEFAULT_TUSHARE_API_URL;
  try {
    endpoint = normalizeTushareUrl(rawApiUrl);
  } catch (err) {
    return {
      ok: false,
      message: err instanceof Error ? err.message : String(err),
      endpoint,
      checkedAt,
      sampleCount: 0,
      samplePreview: [],
    };
  }

  try {
    const end = new Date();
    const start = new Date(end.getTime() - 14 * 86_400_000);
    const cal = await callTushareApi(
      token,
      "trade_cal",
      {
        exchange: "SSE",
        start_date: formatYmd(start),
        end_date: formatYmd(end),
        is_open: "1",
      },
      "exchange,cal_date,is_open",
      endpoint,
      timeoutMs,
    );
    const latestDays = cal.rows
      .map((r) => String(r.cal_date ?? ""))
      .filter(Boolean)
      .sort()
      .slice(-3);
    return {
      ok: true,
      message: `连接成功 · Tushare Pro 鉴权有效（最近上交所交易日：${latestDays.join("、") || "已返回"}）`,
      endpoint,
      checkedAt,
      sampleApi: "trade_cal",
      sampleCount: cal.totalReturned,
      samplePreview: cal.rows.slice(-5),
    };
  } catch (calErr) {
    // Fallback to stock_basic (limit 3) in case a proxy only exposes stock_basic
    try {
      const basic = await callTushareApi(
        token,
        "stock_basic",
        { list_status: "L", limit: 3 },
        "ts_code,name,industry",
        endpoint,
        timeoutMs,
      );
      const names = basic.rows
        .slice(0, 3)
        .map((r) => `${String(r.ts_code ?? "")}(${String(r.name ?? "")})`)
        .join("、");
      return {
        ok: true,
        message: `连接成功 · Tushare Pro 鉴权有效（样本标的：${names || `${basic.totalReturned} 条`}）`,
        endpoint,
        checkedAt,
        sampleApi: "stock_basic",
        sampleCount: basic.totalReturned,
        samplePreview: basic.rows.slice(0, 3),
      };
    } catch {
      return {
        ok: false,
        message: calErr instanceof Error ? calErr.message : String(calErr),
        endpoint,
        checkedAt,
        sampleCount: 0,
        samplePreview: [],
      };
    }
  }
}
