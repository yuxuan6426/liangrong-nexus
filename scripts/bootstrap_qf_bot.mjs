#!/usr/bin/env node
/**
 * 量融智枢 · QF Bot Windows 初始化与预置团队装配脚本 (bootstrap_qf_bot.mjs)
 *
 * 作用：
 * 1. 安全读取 D:\Q-Fintelligence\.env 到当前进程内存环境（绝不打印、记录或回显任何密钥值）；
 * 2. 预置 Electron 桌面端简体中文偏好 (desktop-prefs.json) 与数据目录 D:\Q-Fintelligence\.runtime\qf-bot-data；
 * 3. 连接已运行的本地 OpenMausBot 服务（或在 --provision-only 模式下临时拉起服务），幂等执行：
 *    - openmausbot team apply D:\Q-Fintelligence\teams\qf-workspace-team.yaml
 *    - 标记首次引导已完成、隐藏通用默认 MausBot、为四位量子金融专家写入定制头像与配色。
 */
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url));
export const WORKSPACE_ROOT = resolve(SCRIPT_DIR, "..");
export const APP_DIR = join(WORKSPACE_ROOT, "app");
export const DATA_DIR = process.env.OMB_DATA_DIR || join(WORKSPACE_ROOT, ".runtime", "qf-bot-data");
export const ELECTRON_USER_DATA = process.env.QF_ELECTRON_USER_DATA || join(WORKSPACE_ROOT, ".runtime", "electron-user-data");
export const TEAM_YAML = join(WORKSPACE_ROOT, "teams", "qf-workspace-team.yaml");
export const AVATAR_DIR = join(WORKSPACE_ROOT, "teams", "qf-quantum-finance", "avatars");

const BOT_VISUALS = {
  "量融统筹官": { color: "#3b82f6", avatarFile: "qf-chief.png" },
  "量化风控师": { color: "#10b981", avatarFile: "qf-quant-risk.png" },
  "量子编译专家": { color: "#8b5cf6", avatarFile: "qf-quantum-architect.png" },
  "实验审计官": { color: "#f59e0b", avatarFile: "qf-audit-reproducer.png" },
};

/** 解析 .env 文件而不打印任何值 */
export function loadDotEnv(envPath = join(WORKSPACE_ROOT, ".env")) {
  const loadedKeys = [];
  if (!existsSync(envPath)) return loadedKeys;
  const raw = readFileSync(envPath, "utf8");
  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const eq = trimmed.indexOf("=");
    if (eq <= 0) continue;
    const key = trimmed.slice(0, eq).trim();
    let val = trimmed.slice(eq + 1).trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1);
    }
    if (key && val && !process.env[key]) {
      process.env[key] = val;
      loadedKeys.push(key);
    }
  }
  return loadedKeys;
}

/** 预置桌面端简体中文与安静引导偏好 */
export function seedDesktopPrefs(userDataDir = ELECTRON_USER_DATA) {
  mkdirSync(userDataDir, { recursive: true });
  const prefsPath = join(userDataDir, "desktop-prefs.json");
  let existing = {};
  if (existsSync(prefsPath)) {
    try {
      existing = JSON.parse(readFileSync(prefsPath, "utf8").replace(/^\uFEFF/, ""));
    } catch {
      existing = {};
    }
  }
  const merged = {
    ...existing,
    language: existing.language || "zh",
    analytics: false,
    seen: Array.from(new Set([
      ...(Array.isArray(existing.seen) ? existing.seen : []),
      "whats-new-2026-11",
      "boat-credit-2026-11",
      "grok-move-2026-11",
      "modelgo-offer-2026-11",
      "teams-2026-11b",
      "whats-new-2026-11b",
    ])),
  };
  writeFileSync(prefsPath, JSON.stringify(merged, null, 2), "utf8");
}

async function waitForServer(baseUrl, timeoutMs = 30_000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`${baseUrl}/api/config`, { signal: AbortSignal.timeout(2_000) });
      if (res.ok) return true;
    } catch {}
    await new Promise((r) => setTimeout(r, 400));
  }
  return false;
}

function runOmbCli(args, env) {
  return new Promise((resolvePromise, rejectPromise) => {
    const child = spawn(
      process.execPath,
      ["--experimental-strip-types", join(APP_DIR, "server", "openmausbot.ts"), ...args],
      { cwd: APP_DIR, env, stdio: ["ignore", "pipe", "pipe"] },
    );
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk) => { stdout += String(chunk); });
    child.stderr.on("data", (chunk) => { stderr += String(chunk); });
    child.on("error", rejectPromise);
    child.on("close", (code) => {
      resolvePromise({ code: code ?? 1, stdout, stderr });
    });
  });
}

async function polishWorkspaceViaApi(baseUrl) {
  // 1. 标记首次引导已完成，打开界面即直达四角色工作台
  await fetch(`${baseUrl}/api/config`, {
    method: "PUT",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      onboarding: {
        completedAt: new Date().toISOString(),
        version: 99,
        reelSeen: true,
        hintsSeen: ["met-chief-v1", "onboarding-cloud-v1"],
      },
    }),
  });

  // 2. 获取当前机器人列表：隐藏默认空白 MausBot，并为四位量融智枢专家设置主题色与几何头像
  const fleetRes = await fetch(`${baseUrl}/api/bots?messages=0`);
  if (!fleetRes.ok) return;
  const fleet = await fleetRes.json();
  const bots = Array.isArray(fleet.bots) ? fleet.bots : [];

  for (const bot of bots) {
    if ((bot.defaultBot || bot.name === "MausBot") && !BOT_VISUALS[bot.name]) {
      await fetch(`${baseUrl}/api/bots/${encodeURIComponent(bot.id)}`, {
        method: "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ welcomed: true, sidebarHidden: true }),
      });
      continue;
    }
    const visual = BOT_VISUALS[bot.name];
    if (!visual) continue;
    const patch = { welcomed: true, color: visual.color, computer: "browser", browser: true };
    const avatarPath = join(AVATAR_DIR, visual.avatarFile);
    if (existsSync(avatarPath) && !bot.avatarUrl) {
      const b64 = readFileSync(avatarPath).toString("base64");
      try {
        const up = await fetch(`${baseUrl}/api/bots/${encodeURIComponent(bot.id)}/avatar`, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ dataUrl: `data:image/png;base64,${b64}` }),
        });
        if (!up.ok) {
          patch.avatarCrop = "mascot";
        }
      } catch {}
    }
    await fetch(`${baseUrl}/api/bots/${encodeURIComponent(bot.id)}`, {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(patch),
    });
  }
}

async function main() {
  const argv = process.argv.slice(2);
  const portIdx = argv.indexOf("--port");
  const port = portIdx >= 0 && argv[portIdx + 1] ? Number(argv[portIdx + 1]) : Number(process.env.OMB_PORT || 8799);
  const provisionOnly = argv.includes("--provision-only");
  const baseUrl = `http://127.0.0.1:${port}`;

  loadDotEnv();
  // 若本地尚未填写 DEEPSEEK_API_KEY，提供安全的占位标记以允许离线完成团队结构预置（用户在 UI 填入或更新 .env 后自动生效）
  const hasRealDeepSeekKey = Boolean(process.env.DEEPSEEK_API_KEY && process.env.DEEPSEEK_API_KEY.trim());
  const childEnv = {
    ...process.env,
    OMB_DATA_DIR: DATA_DIR,
    OMB_PORT: String(port),
    OMB_DEV_TRUST_LOCAL_BROWSER: "1",
    OMB_STATIC_DIR: join(APP_DIR, "dist"),
    OMB_SKILLS_DIR: join(APP_DIR, "skills"),
    OPENAI_COMPAT_MODEL: process.env.DEEPSEEK_MODEL || "deepseek-flash",
    ...(hasRealDeepSeekKey ? {} : { DEEPSEEK_API_KEY: "SET_DEEPSEEK_API_KEY_IN_DOTENV" }),
  };

  mkdirSync(DATA_DIR, { recursive: true });
  seedDesktopPrefs();

  let spawnedServer = null;
  const alreadyUp = await waitForServer(baseUrl, 1_500);
  if (!alreadyUp) {
    if (!provisionOnly) {
      console.error(`[qf-bot] 未检测到运行在 ${baseUrl} 的服务，请先启动服务或传入 --provision-only。`);
      process.exit(1);
    }
    spawnedServer = spawn(
      process.execPath,
      [
        "--experimental-strip-types",
        join(APP_DIR, "server", "openmausbot.ts"),
        "serve",
        "--port",
        String(port),
        "--data-dir",
        DATA_DIR,
        "--no-pair",
        "--no-open",
      ],
      { cwd: APP_DIR, env: childEnv, stdio: ["ignore", "pipe", "pipe"] },
    );
    const ready = await waitForServer(baseUrl, 35_000);
    if (!ready) {
      spawnedServer.kill();
      console.error(`[qf-bot] 本地服务在端口 ${port} 启动超时。`);
      process.exit(1);
    }
  }

  try {
    const applyArgs = ["team", "apply", TEAM_YAML, "--port", String(port)];
    if (hasRealDeepSeekKey) applyArgs.push("--rotate-secrets");
    const res = await runOmbCli(applyArgs, childEnv);
    if (res.code !== 0) {
      console.error(`[qf-bot] team apply 失败 (exit=${res.code}):\n${res.stderr || res.stdout}`);
      process.exitCode = res.code;
      return;
    }
    await polishWorkspaceViaApi(baseUrl);
    console.log(res.stdout.trim());
    console.log(`[qf-bot] 量融智枢 4 角色团队与 #量融智枢实验室 频道已在 ${DATA_DIR} 就绪。`);
  } finally {
    if (spawnedServer) {
      spawnedServer.kill("SIGTERM");
      await new Promise((r) => setTimeout(r, 800));
      try { spawnedServer.kill("SIGKILL"); } catch {}
    }
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((err) => {
    console.error("[qf-bot] bootstrap 异常:", err?.message ?? err);
    process.exit(1);
  });
}
