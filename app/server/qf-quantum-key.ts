import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";

export interface TianyanKeyStatus {
  configured: boolean;
  last4?: string;
  source?: "saved" | "env";
}

interface StoredQuantumCreds {
  tianyanApiKey?: string;
  updatedAt?: string;
}

const CRED_FILE = "qf-quantum-credentials.json";

function credPath(dataDir: string): string {
  return join(dataDir, CRED_FILE);
}

function readStoredKey(dataDir: string): string {
  const file = credPath(dataDir);
  if (!existsSync(file)) return "";
  try {
    const parsed = JSON.parse(readFileSync(file, "utf8")) as StoredQuantumCreds;
    return typeof parsed.tianyanApiKey === "string" ? parsed.tianyanApiKey.trim() : "";
  } catch {
    return "";
  }
}

const TIANYAN_ENV_KEYS = [
  "TIANYAN_API_KEY",
  "TIANYAN_CONNECTION_KEY",
  "TIANYAN287_CONNECTION_KEY",
  "TIANYAN176_CONNECTION_KEY",
] as const;

function syncWorkspaceDotEnv(apiKey: string): void {
  const root = process.env.QF_WORKSPACE_ROOT?.trim();
  if (!root) return;
  const envFile = join(root, ".env");
  if (!existsSync(envFile)) return;
  try {
    const raw = readFileSync(envFile, "utf8");
    const eol = raw.includes("\r\n") ? "\r\n" : "\n";
    const lines = raw.split(/\r?\n/);
    const targets = new Map<string, boolean>(TIANYAN_ENV_KEYS.map((k) => [k, false]));
    const updated = lines.map((line) => {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith("#")) return line;
      const eq = line.indexOf("=");
      if (eq <= 0) return line;
      const key = line.slice(0, eq).trim();
      if (targets.has(key)) {
        targets.set(key, true);
        return `${key}=${apiKey}`;
      }
      return line;
    });
    for (const [key, seen] of targets.entries()) {
      if (!seen) updated.push(`${key}=${apiKey}`);
    }
    writeFileSync(envFile, updated.join(eol), "utf8");
  } catch {
    // Non-fatal: runtime credential store & process.env already updated.
  }
}

export function getEffectiveTianyanKey(dataDir: string): string {
  const saved = readStoredKey(dataDir);
  if (saved) return saved;
  for (const name of TIANYAN_ENV_KEYS) {
    const val = process.env[name]?.trim();
    if (val) return val;
  }
  return "";
}

export function hydrateTianyanKeyEnv(dataDir: string): void {
  const effective = getEffectiveTianyanKey(dataDir);
  if (effective) {
    for (const name of TIANYAN_ENV_KEYS) {
      process.env[name] = effective;
    }
  }
}

export function getTianyanKeyStatus(dataDir: string): TianyanKeyStatus {
  const saved = readStoredKey(dataDir);
  if (saved) {
    return {
      configured: true,
      last4: saved.slice(-4),
      source: "saved",
    };
  }
  const fromEnv = getEffectiveTianyanKey(dataDir);
  if (fromEnv) {
    return {
      configured: true,
      last4: fromEnv.slice(-4),
      source: "env",
    };
  }
  return { configured: false };
}

export function saveTianyanKey(dataDir: string, rawKey: string): TianyanKeyStatus {
  const cleaned = rawKey.trim();
  const file = credPath(dataDir);
  mkdirSync(dirname(file), { recursive: true });
  const payload: StoredQuantumCreds = cleaned
    ? { tianyanApiKey: cleaned, updatedAt: new Date().toISOString() }
    : { updatedAt: new Date().toISOString() };
  writeFileSync(file, JSON.stringify(payload, null, 2), { encoding: "utf8", mode: 0o600 });

  if (cleaned) {
    for (const name of TIANYAN_ENV_KEYS) {
      process.env[name] = cleaned;
    }
  } else {
    for (const name of TIANYAN_ENV_KEYS) {
      delete process.env[name];
    }
  }
  syncWorkspaceDotEnv(cleaned);
  return getTianyanKeyStatus(dataDir);
}
