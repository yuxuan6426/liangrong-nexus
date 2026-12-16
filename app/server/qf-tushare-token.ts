import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { DEFAULT_TUSHARE_API_URL, normalizeTushareUrl } from "./qf-tushare-client.ts";

export interface TushareTokenStatus {
  configured: boolean;
  last4?: string;
  apiUrl: string;
  customUrl: boolean;
  source?: "saved" | "env";
}

interface StoredTushareCreds {
  tushareToken?: string;
  apiUrl?: string;
  updatedAt?: string;
}

const CRED_FILE = "qf-tushare-credentials.json";

function credPath(dataDir: string): string {
  return join(dataDir, CRED_FILE);
}

function readStoredCreds(dataDir: string): StoredTushareCreds {
  const file = credPath(dataDir);
  if (!existsSync(file)) return {};
  try {
    return JSON.parse(readFileSync(file, "utf8")) as StoredTushareCreds;
  } catch {
    return {};
  }
}

function syncWorkspaceDotEnv(token: string, apiUrl: string): void {
  const root = process.env.QF_WORKSPACE_ROOT?.trim();
  if (!root) return;
  const envFile = join(root, ".env");
  if (!existsSync(envFile)) return;
  try {
    const raw = readFileSync(envFile, "utf8");
    const eol = raw.includes("\r\n") ? "\r\n" : "\n";
    const lines = raw.split(/\r?\n/);
    const customUrl = apiUrl && apiUrl !== DEFAULT_TUSHARE_API_URL ? apiUrl : "";
    let seenToken = false;
    let seenUrl = false;
    const updated = lines.map((line) => {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith("#")) return line;
      const eq = line.indexOf("=");
      if (eq <= 0) return line;
      const key = line.slice(0, eq).trim();
      if (key === "TUSHARE_TOKEN") {
        seenToken = true;
        return `TUSHARE_TOKEN=${token}`;
      }
      if (key === "TUSHARE_API_URL") {
        seenUrl = true;
        return `TUSHARE_API_URL=${customUrl}`;
      }
      return line;
    });
    if (!seenToken) updated.push(`TUSHARE_TOKEN=${token}`);
    if (!seenUrl && customUrl) updated.push(`TUSHARE_API_URL=${customUrl}`);
    writeFileSync(envFile, updated.join(eol), "utf8");
  } catch {
    // Non-fatal: runtime credential store & process.env already updated.
  }
}

export function getEffectiveTushareConfig(dataDir: string): { token: string; apiUrl: string } {
  const stored = readStoredCreds(dataDir);
  const token = (stored.tushareToken ?? "").trim() || (process.env.TUSHARE_TOKEN ?? "").trim();
  const rawUrl = (stored.apiUrl ?? "").trim() || (process.env.TUSHARE_API_URL ?? "").trim();
  let apiUrl = DEFAULT_TUSHARE_API_URL;
  if (rawUrl) {
    try {
      apiUrl = normalizeTushareUrl(rawUrl);
    } catch {
      apiUrl = DEFAULT_TUSHARE_API_URL;
    }
  }
  return { token, apiUrl };
}

export function hydrateTushareEnv(dataDir: string): void {
  const { token, apiUrl } = getEffectiveTushareConfig(dataDir);
  if (token) process.env.TUSHARE_TOKEN = token;
  if (apiUrl && apiUrl !== DEFAULT_TUSHARE_API_URL) {
    process.env.TUSHARE_API_URL = apiUrl;
  }
}

export function getTushareStatus(dataDir: string): TushareTokenStatus {
  const stored = readStoredCreds(dataDir);
  const savedToken = (stored.tushareToken ?? "").trim();
  const effective = getEffectiveTushareConfig(dataDir);
  const customUrl = effective.apiUrl !== DEFAULT_TUSHARE_API_URL;
  if (savedToken) {
    return {
      configured: true,
      last4: savedToken.slice(-4),
      apiUrl: effective.apiUrl,
      customUrl,
      source: "saved",
    };
  }
  if (effective.token) {
    return {
      configured: true,
      last4: effective.token.slice(-4),
      apiUrl: effective.apiUrl,
      customUrl,
      source: "env",
    };
  }
  return {
    configured: false,
    apiUrl: effective.apiUrl,
    customUrl,
  };
}

export function saveTushareConfig(
  dataDir: string,
  opts: { token?: string; apiUrl?: string; clear?: boolean },
): TushareTokenStatus {
  const stored = readStoredCreds(dataDir);
  const file = credPath(dataDir);
  mkdirSync(dirname(file), { recursive: true });

  const normalizedUrl = opts.clear
    ? DEFAULT_TUSHARE_API_URL
    : opts.apiUrl !== undefined
      ? normalizeTushareUrl(opts.apiUrl)
      : stored.apiUrl
        ? normalizeTushareUrl(stored.apiUrl)
        : DEFAULT_TUSHARE_API_URL;

  const nextToken = opts.clear
    ? ""
    : opts.token !== undefined && opts.token.trim()
      ? opts.token.trim()
      : (stored.tushareToken ?? "").trim() || (process.env.TUSHARE_TOKEN ?? "").trim();

  const payload: StoredTushareCreds = {
    ...(nextToken ? { tushareToken: nextToken } : {}),
    ...(normalizedUrl !== DEFAULT_TUSHARE_API_URL ? { apiUrl: normalizedUrl } : {}),
    updatedAt: new Date().toISOString(),
  };
  writeFileSync(file, JSON.stringify(payload, null, 2), { encoding: "utf8", mode: 0o600 });

  if (nextToken) {
    process.env.TUSHARE_TOKEN = nextToken;
  } else {
    delete process.env.TUSHARE_TOKEN;
  }
  if (normalizedUrl !== DEFAULT_TUSHARE_API_URL) {
    process.env.TUSHARE_API_URL = normalizedUrl;
  } else {
    delete process.env.TUSHARE_API_URL;
  }

  syncWorkspaceDotEnv(nextToken, normalizedUrl);
  return getTushareStatus(dataDir);
}
