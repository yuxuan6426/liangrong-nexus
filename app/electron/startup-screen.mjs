import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import nativeText from "./native-text.cjs";

const attribute = (value) => String(value).replaceAll("&", "&amp;").replaceAll('"', "&quot;").replaceAll("<", "&lt;");

export function startupScreenHtml(iconPath, { t = nativeText.englishText.t, lang = "en" } = {}) {
  const icon = fs.readFileSync(iconPath).toString('base64');
  return `<!doctype html><html lang="${attribute(lang)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'"><title>量融智枢</title><style>
  *{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;overflow:hidden;font-family:Segoe UI,Microsoft YaHei UI,system-ui,sans-serif;color:#0f294d;background:transparent}
  main{height:100%;position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;border:1px solid #bfdbfe;border-radius:22px;background:radial-gradient(ellipse at 50% 18%,#ffffff 0,#f0f7ff 60%,#e0eeff 100%);box-shadow:0 20px 50px rgba(21,94,239,.18);-webkit-app-region:drag}
  img{width:82px;height:82px;object-fit:contain;border-radius:18px;margin-bottom:16px;user-select:none;-webkit-user-drag:none;box-shadow:0 10px 26px rgba(21,94,239,.16)}
  h1{font-size:24px;line-height:1.25;font-weight:700;letter-spacing:.04em;color:#0b3b7c;margin:0 0 6px}
  .sub{font-size:12px;color:#3b6ea5;margin:0 0 22px;letter-spacing:.03em}
  .status{display:flex;align-items:center;gap:9px;color:#33547d;font-size:12.5px;line-height:18px}
  .spinner{width:14px;height:14px;border-radius:50%;border:2px solid #bfdbfe;border-top-color:#155eef;animation:spin .9s linear infinite}
  button{position:absolute;right:13px;top:13px;width:30px;height:30px;display:grid;place-items:center;padding:0;color:#64748b;border:0;border-radius:8px;background:transparent;cursor:pointer;-webkit-app-region:no-drag}
  button:hover{color:#0f294d;background:#dbeafe80}button:focus-visible{outline:2px solid #155eef;outline-offset:2px}button svg{pointer-events:none}
  @keyframes spin{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){.spinner{animation:none;border-color:#155eef}}
  </style></head><body><main><button aria-label="${attribute(t("native.common.close"))}" onclick="window.startupScreen.close()"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg></button><img src="data:image/png;base64,${icon}" alt=""><h1>量融智枢</h1><div class="status" role="status"><span class="spinner" aria-hidden="true"></span>正在启动…</div></main></body></html>`;
}

export function createStartupScreen({
  BrowserWindow, iconPath, platform = process.platform, isQuitting, onQuit,
  onHide, isHidden = () => false, onShow, onFinished, onReveal, t, lang,
}) {
  let disposed = false, revealed = false, fallback, resolveReady;
  const ready = new Promise(resolve => { resolveReady = resolve; });
  const splash = new BrowserWindow({
    width: 440, height: 300, resizable: false, maximizable: false,
    fullscreenable: false, frame: false, transparent: true,
    backgroundColor: "#00000000", show: false, icon: iconPath,
    title: "量融智枢", autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true, sandbox: true, nodeIntegration: false,
      preload: fileURLToPath(new URL("./startup-screen-preload.cjs", import.meta.url)),
    },
  });
  splash.setMenu(null);
  const dispose = () => {
    if (disposed) return;
    disposed = true;
    clearTimeout(fallback);
    resolveReady();
    if (!splash.isDestroyed()) splash.destroy();
    onFinished?.();
  };
  splash.on("close", event => {
    if (disposed || isQuitting()) return;
    event.preventDefault();
    if (platform === "win32" && onHide) onHide(splash);
    else onQuit();
  });
  // Renderer window.close() bypasses BrowserWindow's cancellable close path, so the page asks for the native one.
  splash.webContents.on("ipc-message", (_event, channel) => {
    if (channel === "startup-screen:close" && !disposed) splash.close();
  });
  let shown = false;
  const showSplash = () => {
    if (shown || disposed || isQuitting()) return;
    shown = true; splash.show(); resolveReady();
  };
  splash.once("ready-to-show", showSplash);
  // Some Wayland compositors (COSMIC) never paint a hidden window, so ready-to-show never comes.
  splash.webContents.once("did-finish-load", () => {
    const grace = setTimeout(showSplash, 500);
    grace.unref?.();
  });
  splash.on("show", () => onShow?.(splash));
  splash.once("closed", resolveReady);
  // The splash stays until the main window replaces it: as the only window, destroying it would quit the app.
  splash.webContents.once("render-process-gone", resolveReady);
  let said = null;
  const say = () => {
    if (said === null || disposed || splash.isDestroyed()) return;
    void splash.webContents.executeJavaScript(`(() => { const line = document.querySelector('.status'); if (line?.lastChild) line.lastChild.textContent = ${JSON.stringify(said)}; })()`).catch(() => {});
  };
  splash.webContents.on("did-finish-load", say);
  const startupFallback = setTimeout(resolveReady, 10_000);
  startupFallback.unref?.();
  void splash.loadURL("data:text/html;charset=utf-8," + encodeURIComponent(startupScreenHtml(iconPath, { t, lang })))
    .catch(resolveReady);
  const attach = (win, { maximized = false } = {}) => {
    const reveal = (via) => {
      if (revealed || win.isDestroyed() || isQuitting()) return;
      revealed = true;
      onReveal?.(isHidden() ? "hidden" : via);
      const minimized = !splash.isDestroyed() && splash.isMinimized();
      if (isHidden()) {
        win.setSkipTaskbar(true);
        win.hide();
        if (maximized) win.once("show", () => win.maximize());
      } else {
        if (maximized) win.maximize();
        if (minimized) { win.showInactive(); win.minimize(); }
        else { win.show(); win.focus(); }
      }
      dispose();
    };
    win.webContents.on("did-finish-load", () => {
      if (revealed || win.isDestroyed() || isQuitting()) return;
      void win.webContents.executeJavaScript(`new Promise(resolve => {
        const root = document.getElementById('root');
        if (!root || root.childElementCount) { resolve(); return; }
        const observer = new MutationObserver(() => {
          if (root.childElementCount) { observer.disconnect(); resolve(); }
        });
        observer.observe(root, { childList: true });
      })`).then(() => reveal("painted"), () => reveal("shown"));
    });
    win.webContents.once("render-process-gone", () => reveal("crashed"));
    win.once("show", () => { if (!revealed) { revealed = true; onReveal?.("shown"); dispose(); } });
    win.once("closed", dispose);
    fallback = setTimeout(() => reveal("timeout"), 10_000);
    fallback.unref?.();
  };
  /** The line under the name, in place of "Opening your workspace…". */
  const status = (text) => { said = String(text); say(); };
  return { ready, attach, dispose, status, window: splash };
}
