// 量融智枢 · QF Bot 桌面端入口 (package.json "main")：
// 1. 自动定位 D:\Q-Fintelligence 工作区根目录，无论从开发目录还是打包后的 QF-Bot.exe 直接双击启动；
// 2. 在主进程与内嵌 Server 启动前自动加载 .env 密钥到内存（绝不回显）、注入 .venv Python 路径、
//    并将数据目录固定到 <workspace>\.runtime\qf-bot-data，预置简体中文界面；
// 3. 启用 Node 编译缓存后进入 ./main.mjs。
import fs from "node:fs";
import module from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { app } from "electron";

import { mainCompileCacheDir, settleCompileCache } from "./main-compile-cache.mjs";

function resolveQfWorkspaceRoot() {
  const candidates = [];
  if (process.env.QF_WORKSPACE_ROOT) candidates.push(process.env.QF_WORKSPACE_ROOT);
  let cursor = path.dirname(process.execPath);
  for (let i = 0; i < 6; i += 1) {
    candidates.push(cursor);
    const parent = path.dirname(cursor);
    if (parent === cursor) break;
    cursor = parent;
  }
  let srcCursor = path.dirname(fileURLToPath(import.meta.url));
  for (let i = 0; i < 5; i += 1) {
    candidates.push(srcCursor);
    const parent = path.dirname(srcCursor);
    if (parent === srcCursor) break;
    srcCursor = parent;
  }
  candidates.push("D:\\Q-Fintelligence");
  for (const dir of candidates) {
    try {
      if (dir && fs.existsSync(path.join(dir, "teams", "qf-workspace-team.yaml"))) {
        return path.resolve(dir);
      }
    } catch {}
  }
  return fs.existsSync("D:\\Q-Fintelligence") ? "D:\\Q-Fintelligence" : null;
}

const qfRoot = resolveQfWorkspaceRoot();
if (qfRoot) {
  process.env.QF_WORKSPACE_ROOT ??= qfRoot;
  const envFile = path.join(qfRoot, ".env");
  if (fs.existsSync(envFile)) {
    try {
      for (const rawLine of fs.readFileSync(envFile, "utf8").split(/\r?\n/)) {
        const line = rawLine.trim();
        if (!line || line.startsWith("#")) continue;
        const eq = line.indexOf("=");
        if (eq <= 0) continue;
        const k = line.slice(0, eq).trim();
        const v = line.slice(eq + 1).trim().replace(/^['"]|['"]$/g, "");
        if (k && v && !process.env[k]) process.env[k] = v;
      }
    } catch {}
  }
  if (process.env.DEEPSEEK_API_KEY) {
    process.env.OPENAI_COMPAT_API_KEY ??= process.env.DEEPSEEK_API_KEY;
    process.env.OMB_DEEPSEEK_API_KEY ??= process.env.DEEPSEEK_API_KEY;
    process.env.OPENAI_COMPAT_URL ??= process.env.DEEPSEEK_BASE_URL || "https://api.deepseek.com/v1";
    process.env.OPENAI_COMPAT_MODEL ??= process.env.DEEPSEEK_MODEL || "deepseek-chat";
  }
  const tianyanKey = process.env.TIANYAN_API_KEY?.trim() || process.env.TIANYAN287_CONNECTION_KEY?.trim();
  if (tianyanKey) {
    process.env.TIANYAN_API_KEY = tianyanKey;
    process.env.TIANYAN287_CONNECTION_KEY = tianyanKey;
  }
  const venvScripts = path.join(qfRoot, ".venv", "Scripts");
  if (fs.existsSync(venvScripts) && !(process.env.PATH || "").toLowerCase().includes(venvScripts.toLowerCase())) {
    process.env.PATH = `${venvScripts}${path.delimiter}${process.env.PATH || ""}`;
  }
  const qfDataDir = path.join(qfRoot, ".runtime", "qf-bot-data");
  fs.mkdirSync(qfDataDir, { recursive: true });
  process.env.OMB_DATA_DIR ||= qfDataDir;

  const qfUserData = process.env.QF_ELECTRON_USER_DATA || path.join(qfRoot, ".runtime", "electron-user-data");
  fs.mkdirSync(qfUserData, { recursive: true });
  try {
    app.setPath("userData", qfUserData);
  } catch {}
  const prefsFile = path.join(qfUserData, "desktop-prefs.json");
  if (!fs.existsSync(prefsFile)) {
    try {
      fs.writeFileSync(
        prefsFile,
        JSON.stringify(
          {
            language: "zh",
            analytics: false,
            seen: [
              "whats-new-2026-11",
              "boat-credit-2026-11",
              "grok-move-2026-11",
              "modelgo-offer-2026-11",
              "teams-2026-11b",
              "whats-new-2026-11b",
            ],
          },
          null,
          2,
        ),
        "utf8",
      );
    } catch {}
  }
}

const root = mainCompileCacheDir({ packaged: app.isPackaged, userData: app.getPath("userData"), resourcesPath: process.resourcesPath });
let enabled = false;
if (root) {
  try {
    enabled = module.enableCompileCache(root).status === module.constants.compileCacheStatus.ENABLED;
  } catch {
  }
}

await import("./main.mjs");

if (enabled) setTimeout(() => settleCompileCache({ module, root }), 10_000).unref();
