import { randomUUID } from "node:crypto";
import type { InstanceConfig, InstanceConfigMap } from "./contracts.ts";
import { lmStudioV1Catalog } from "./drivers/local-inject.ts";
import { OLLAMA_PLACEHOLDER_KEY, onOllamaPort, probeOllama } from "./drivers/ollama.ts";
import { onThisNetwork } from "./drivers/openai-compat.ts";
import { ADDED_ENDPOINT_PREFIX, endpointBaseUrl } from "./openai-compat-endpoints.ts";

export interface ProbedModelItem {
  id: string;
  label: string;
  ownedBy?: string;
}

export interface ProbeModelsInput {
  url: string;
  key?: string;
  instanceId?: string;
  catalog?: "ollama" | "lmstudio" | "openai";
}

export type ProbeModelsResult =
  | { ok: true; models: ProbedModelItem[]; count: number; source: "ollama" | "lmstudio" | "openai" }
  | { ok: false; error: string };

export interface UpsertQfProviderInput {
  instanceId?: string;
  displayName: string;
  url: string;
  key?: string;
  models?: string[];
  catalog?: "ollama" | "lmstudio";
}

function loopbackLmStudioV1Url(baseUrl: string): string | null {
  try {
    const parsed = new URL(baseUrl);
    const host = parsed.hostname.toLowerCase();
    if (host !== "127.0.0.1" && host !== "localhost" && host !== "::1") return null;
    if (parsed.pathname.replace(/\/+$/, "") !== "/v1") return null;
    return `${parsed.origin}/api/v1/models`;
  } catch {
    return null;
  }
}

export function resolveSavedKeyForOrigin(
  instances: InstanceConfigMap,
  instanceId: string | undefined,
  targetUrl: string,
  fallbackOpenAiCompat?: { url?: string; apiKey?: string },
): string {
  if (!instanceId) return "";
  let targetOrigin: string;
  try {
    targetOrigin = new URL(targetUrl).origin;
  } catch {
    return "";
  }
  const entry = instances[instanceId];
  const cfg = (entry?.config ?? {}) as Record<string, unknown>;
  const savedUrl =
    (typeof cfg.url === "string" && cfg.url) ||
    (instanceId === "openaiCompat" ? fallbackOpenAiCompat?.url || process.env.OPENAI_COMPAT_URL || "" : "");
  const savedKey =
    (typeof cfg.key === "string" && cfg.key) ||
    (instanceId === "openaiCompat"
      ? fallbackOpenAiCompat?.apiKey || process.env.OPENAI_COMPAT_API_KEY || process.env.DEEPSEEK_API_KEY || ""
      : "");
  if (!savedKey) return "";
  if (savedKey === OLLAMA_PLACEHOLDER_KEY) return savedKey;
  if (!savedUrl) return "";
  try {
    return new URL(savedUrl).origin === targetOrigin ? savedKey : "";
  } catch {
    return "";
  }
}

function normalizeModelRows(raw: unknown): ProbedModelItem[] {
  const rows = Array.isArray(raw)
    ? raw
    : raw && typeof raw === "object" && Array.isArray((raw as { data?: unknown }).data)
      ? (raw as { data: unknown[] }).data
      : [];
  const seen = new Set<string>();
  const models: ProbedModelItem[] = [];
  for (const row of rows) {
    if (!row || typeof row !== "object") continue;
    const rec = row as Record<string, unknown>;
    const rawId = typeof rec.id === "string" ? rec.id.trim() : "";
    if (!rawId || seen.has(rawId)) continue;
    seen.add(rawId);
    const label = typeof rec.name === "string" && rec.name.trim() ? rec.name.trim() : rawId;
    const ownedBy = typeof rec.owned_by === "string" && rec.owned_by.trim() ? rec.owned_by.trim() : undefined;
    models.push({ id: rawId, label, ...(ownedBy ? { ownedBy } : {}) });
  }
  models.sort((a, b) => a.id.localeCompare(b.id));
  return models;
}

export async function probeProviderModels(
  input: ProbeModelsInput,
  savedKeyLookup: (instanceId: string | undefined, baseUrl: string) => string,
): Promise<ProbeModelsResult> {
  const baseUrl = endpointBaseUrl(input.url ?? "");
  if (!baseUrl) {
    return { ok: false, error: "请输入有效的 http:// 或 https:// 接口地址（Base URL）。" };
  }
  const explicitKey = typeof input.key === "string" ? input.key.trim() : "";
  if (/^https?:\/\//i.test(explicitKey)) {
    return { ok: false, error: "API Key 看起来是一个网址，请粘贴平台生成的密钥字符串。" };
  }
  const local = onThisNetwork(baseUrl);
  const effectiveKey = explicitKey || savedKeyLookup(input.instanceId, baseUrl) || (local ? OLLAMA_PLACEHOLDER_KEY : "");

  // 1. Ollama native /api/tags probe when targeting Ollama
  const tryOllama = input.catalog === "ollama" || onOllamaPort(baseUrl);
  if (tryOllama) {
    try {
      const status = await probeOllama(baseUrl, { key: effectiveKey || undefined, timeoutMs: 8_000 });
      if (status.state === "ready" || status.state === "no-models") {
        const models: ProbedModelItem[] = status.models.map((m) => ({
          id: m.name,
          label: m.name,
          ownedBy: "ollama",
        }));
        if (models.length === 0) {
          return { ok: false, error: "已连接本地 Ollama，但尚未拉取任何模型（请先执行 ollama pull）。" };
        }
        return { ok: true, models, count: models.length, source: "ollama" };
      }
    } catch {
      // Fallback to /models below
    }
  }

  // 2. LM Studio native /api/v1/models probe when on loopback
  if (input.catalog === "lmstudio") {
    const nativeUrl = loopbackLmStudioV1Url(baseUrl);
    if (nativeUrl) {
      try {
        const nativeResp = await fetch(nativeUrl, {
          headers: effectiveKey ? { authorization: `Bearer ${effectiveKey}` } : undefined,
          signal: AbortSignal.timeout(8_000),
        });
        if (nativeResp.ok) {
          const parsed = lmStudioV1Catalog(await nativeResp.json());
          if (parsed?.ids.length) {
            const models = parsed.ids.map((id) => ({ id, label: id, ownedBy: "lmstudio" }));
            return { ok: true, models, count: models.length, source: "lmstudio" };
          }
        }
      } catch {
        // Fallback to /models below
      }
    }
  }

  // 3. Standard OpenAI-compatible GET /models
  if (!effectiveKey && !local) {
    return { ok: false, error: "请先填入该平台的 API Key，再点击拉取模型列表。" };
  }
  try {
    const headers: Record<string, string> = { accept: "application/json" };
    if (effectiveKey) headers.authorization = `Bearer ${effectiveKey}`;
    const resp = await fetch(`${baseUrl}/models`, {
      method: "GET",
      headers,
      redirect: "follow",
      signal: AbortSignal.timeout(10_000),
    });
    if (resp.status === 401 || resp.status === 403) {
      return { ok: false, error: `鉴权失败（HTTP ${resp.status}），请检查 API Key 是否正确或已启用对应权限。` };
    }
    if (resp.status === 404) {
      return { ok: false, error: "该平台接口未开放 /models 自动拉取（HTTP 404），请直接在下方手动填写模型 ID。" };
    }
    if (resp.status === 429) {
      return { ok: false, error: "请求过于频繁（HTTP 429），请稍后重试。" };
    }
    if (!resp.ok) {
      return { ok: false, error: `拉取模型列表失败（HTTP ${resp.status}），可检查接口地址或手动填写模型 ID。` };
    }
    const body = await resp.json();
    const models = normalizeModelRows(body);
    if (!models.length) {
      return { ok: false, error: "接口已连通，但返回的模型列表为空，请在下方手动填写模型 ID。" };
    }
    return { ok: true, models, count: models.length, source: "openai" };
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    if (/abort|timeout/i.test(msg)) {
      return { ok: false, error: "拉取模型列表超时（10 秒），请检查网络连接或本地模型服务是否已启动。" };
    }
    return { ok: false, error: `无法连接到该接口地址，请检查服务是否启动或网络代理配置（${msg.slice(0, 120)}）。` };
  }
}

export function upsertQfProvider(
  instances: InstanceConfigMap,
  input: UpsertQfProviderInput,
  fallbackOpenAiCompat?: { url?: string; apiKey?: string },
): { instanceId: string; isBuiltIn: boolean; url: string; key: string; models: string[] } | { error: string; status: number } {
  const displayName = (input.displayName ?? "").trim();
  if (!displayName || displayName.length > 80) {
    return { status: 400, error: "请输入平台名称（1–80 个字符）。" };
  }
  const url = endpointBaseUrl(input.url ?? "");
  if (!url) {
    return { status: 400, error: "请输入有效的 http:// 或 https:// 接口地址（Base URL）。" };
  }
  const rawKey = typeof input.key === "string" ? input.key.trim() : "";
  if (/^https?:\/\//i.test(rawKey)) {
    return { status: 400, error: "API Key 看起来是一个网址，请粘贴平台密钥本身。" };
  }
  const models = [...new Set((input.models ?? []).map((m) => m.trim()).filter(Boolean))];
  if (models.length > 64 || models.some((m) => m.length > 200)) {
    return { status: 400, error: "最多支持 64 个手动模型 ID，单个名称不超过 200 个字符。" };
  }

  const local = onThisNetwork(url);
  const existingId = input.instanceId?.trim() || "";
  const existingEntry: InstanceConfig | undefined = existingId ? instances[existingId] : undefined;

  if (existingId && existingEntry) {
    if (existingEntry.driver !== "openai-compat") {
      return { status: 400, error: "仅支持编辑 OpenAI 兼容类型的模型接入点。" };
    }
    const prevCfg = (existingEntry.config ?? {}) as Record<string, unknown>;
    const savedUrl =
      (typeof prevCfg.url === "string" && prevCfg.url) ||
      (existingId === "openaiCompat" ? fallbackOpenAiCompat?.url || "" : "");
    const savedKey =
      (typeof prevCfg.key === "string" && prevCfg.key) ||
      (existingId === "openaiCompat" ? fallbackOpenAiCompat?.apiKey || "" : "");

    let originDiffers = false;
    try {
      originDiffers = !savedUrl || new URL(savedUrl).origin !== new URL(url).origin;
    } catch {
      originDiffers = true;
    }
    if (!rawKey && !local && originDiffers && savedKey !== OLLAMA_PLACEHOLDER_KEY) {
      return { status: 400, error: "更换接口域名后请重新输入对应平台的 API Key。" };
    }
    const effectiveKey = rawKey || savedKey || (local ? OLLAMA_PLACEHOLDER_KEY : "");
    if (!effectiveKey) {
      return { status: 400, error: "请输入该平台的 API Key。" };
    }
    const nextCfg: Record<string, unknown> = { ...prevCfg, url, key: effectiveKey };
    if (models.length > 0) {
      nextCfg.managedModels = models;
      nextCfg.model = models[0];
    } else {
      delete nextCfg.managedModels;
    }
    if (input.catalog) nextCfg.catalog = input.catalog;
    else delete nextCfg.catalog;

    instances[existingId] = {
      ...existingEntry,
      driver: "openai-compat",
      displayName,
      access: "api",
      config: nextCfg,
    };
    return { instanceId: existingId, isBuiltIn: existingId === "openaiCompat", url, key: effectiveKey, models };
  }

  const effectiveKey = rawKey || (local ? OLLAMA_PLACEHOLDER_KEY : "");
  if (!effectiveKey) {
    return { status: 400, error: "请输入该平台的 API Key（本地模型可留空）。" };
  }
  const instanceId = `${ADDED_ENDPOINT_PREFIX}${randomUUID()}`;
  const nextCfg: Record<string, unknown> = {
    url,
    key: effectiveKey,
    ...(models.length > 0 ? { managedModels: models, model: models[0] } : {}),
    ...(input.catalog ? { catalog: input.catalog } : {}),
  };
  instances[instanceId] = {
    driver: "openai-compat",
    displayName,
    access: "api",
    config: nextCfg,
  };
  return { instanceId, isBuiltIn: false, url, key: effectiveKey, models };
}
