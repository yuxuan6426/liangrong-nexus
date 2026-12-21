import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

export const QF_BROWSER_POLICY = {
  enabled: true,
  engine: "chrome" as const,
  surface: "pane" as const,
  interactivePane: true,
  personControl: true,
  allowMyChrome: false,
  idleTimeoutMinutes: 10,
  egressPolicy: "open" as const,
};

export interface QfRuntimeBrandSeed {
  name: string;
  tagline: string;
  accent: string;
}

export const QF_BRAND_SEED: QfRuntimeBrandSeed = {
  name: "量融智枢",
  tagline: "量子-经典混合投研与天衍-287 真机审计工作台",
  accent: "#155eef",
};

/**
 * Seed OpenMausBot v0.1.209 native brand.json into DATA_DIR on startup.
 */
export function seedQfRuntimeBrandAndBrowser(dataDir: string): void {
  try {
    mkdirSync(dataDir, { recursive: true });
    const brandFile = join(dataDir, "brand.json");
    let shouldWriteBrand = !existsSync(brandFile);
    if (!shouldWriteBrand) {
      try {
        const current = JSON.parse(readFileSync(brandFile, "utf8")) as { name?: string };
        if (!current?.name || /openmausbot|mausbot/i.test(current.name)) {
          shouldWriteBrand = true;
        }
      } catch {
        shouldWriteBrand = true;
      }
    }
    if (shouldWriteBrand) {
      writeFileSync(brandFile, JSON.stringify(QF_BRAND_SEED, null, 2) + "\n", "utf8");
    }
    // One-time v0.1.209 upgrade migration: switch legacy v0.1.184 computer="off" bots to computer="browser"
    // so the built-in Chrome CDP browser is mounted without requiring desktop CUA permission.
    const migrationStamp = join(dataDir, ".qf-v209-browser-migrated");
    const botsFile = join(dataDir, "bots.json");
    if (existsSync(botsFile)) {
      try {
        const raw = JSON.parse(readFileSync(botsFile, "utf8")) as unknown;
        const list = Array.isArray(raw)
          ? (raw as Array<Record<string, unknown>>)
          : raw && typeof raw === "object" && Array.isArray((raw as { bots?: unknown }).bots)
            ? ((raw as { bots: Array<Record<string, unknown>> }).bots)
            : null;
        if (list) {
          let touched = false;
          // Prune any leftover upstream default MausBot once domain bots exist
          const domainBots = list.filter((b) => b && !b.defaultBot && !/^(Open)?MausBot$/i.test(String(b.name ?? "").trim()));
          if (domainBots.length > 0 && domainBots.length !== list.length) {
            list.splice(0, list.length, ...domainBots);
            touched = true;
          }
          if (!existsSync(migrationStamp)) {
            for (const bot of list) {
              if (bot && typeof bot === "object" && bot.computer === "off" && bot.browser !== false) {
                bot.computer = "browser";
                touched = true;
              }
            }
            writeFileSync(migrationStamp, new Date().toISOString() + "\n", "utf8");
          }
          if (touched) {
            writeFileSync(botsFile, JSON.stringify(raw, null, 2) + "\n", "utf8");
          }
        }
      } catch {
        // Non-fatal
      }
    }
  } catch {
    // Non-fatal: UI still falls back to QF_BRAND_NAME.
  }
}

/**
 * Ensure native Chrome CDP browser engine ("chrome" + "pane") is active by default so the
 * built-in browser reuses the system Chrome installation directly with zero external downloads.
 */
export function applyQfStartupBrowserDefaults(
  cfgObj: object,
  saveConfig?: (patch: Record<string, unknown>) => void,
): void {
  if (!saveConfig) return;
  const cfg = cfgObj as Record<string, unknown>;
  const existing = (cfg.browserEngine && typeof cfg.browserEngine === "object" ? cfg.browserEngine : {}) as Record<string, unknown>;
  const nextBrowser: Record<string, unknown> = { ...existing };
  let changed = false;
  if (nextBrowser.engine === undefined) {
    nextBrowser.engine = QF_BROWSER_POLICY.engine;
    changed = true;
  }
  if (nextBrowser.surface === undefined && nextBrowser.engine === "chrome") {
    nextBrowser.surface = QF_BROWSER_POLICY.surface;
    changed = true;
  }
  if (nextBrowser.idleTimeoutMinutes === undefined) {
    nextBrowser.idleTimeoutMinutes = QF_BROWSER_POLICY.idleTimeoutMinutes;
    changed = true;
  }
  if (changed) {
    try {
      saveConfig({ browserEngine: nextBrowser });
    } catch {
      // Non-fatal
    }
  }
}

export function getQfRuntimePolicy() {
  return {
    brand: QF_BRAND_SEED,
    browser: QF_BROWSER_POLICY,
    upstreamVersion: "0.1.209",
    productVersion: "2.2.0",
  };
}
