import { useEffect, useState } from "react";
import { CheckCircle2, ChevronDown, Database, Eye, EyeOff, Globe, KeyRound, Loader2, PlugZap, Trash2 } from "lucide-react";
import { serverFetch } from "@/lib/relay-server";
import { SettingsGroup, SettingsRows } from "../SettingsPrimitives";

interface TushareStatus {
  configured: boolean;
  last4?: string;
  apiUrl: string;
  customUrl: boolean;
}

interface TushareTestResult {
  ok: boolean;
  message: string;
  endpoint?: string;
  sampleCount?: number;
}

const DEFAULT_API_URL = "https://api.tushare.pro";

export function QfTushareCard() {
  const [status, setStatus] = useState<TushareStatus>({
    configured: false,
    apiUrl: DEFAULT_API_URL,
    customUrl: false,
  });
  const [token, setToken] = useState("");
  const [apiUrl, setApiUrl] = useState("");
  const [showAdvancedUrl, setShowAdvancedUrl] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    let alive = true;
    void serverFetch("/api/qf/tushare-token")
      .then((res) => (res.ok ? res.json() : null))
      .then((data: TushareStatus | null) => {
        if (!alive || !data) return;
        setStatus(data);
        if (data.customUrl) {
          setApiUrl(data.apiUrl);
          setShowAdvancedUrl(true);
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  const submitSave = async (opts: { clear?: boolean } = {}) => {
    setSaving(true);
    setFeedback(null);
    try {
      const payload = opts.clear
        ? { clear: true }
        : {
            token: token.trim() || undefined,
            apiUrl: apiUrl.trim() || DEFAULT_API_URL,
          };
      const res = await serverFetch("/api/qf/tushare-token", {
        method: "PUT",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
      });
      const body = (await res.json().catch(() => ({}))) as TushareStatus & { error?: string };
      if (!res.ok) throw new Error(body.error || "保存失败");
      setStatus(body);
      setToken("");
      if (!body.customUrl) setApiUrl("");
      setFeedback({
        tone: "ok",
        text: opts.clear ? "已清除 Tushare 凭据" : "已保存，工作区行情工具即时生效",
      });
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "保存失败，请重试" });
    } finally {
      setSaving(false);
    }
  };

  const runTest = async () => {
    setTesting(true);
    setFeedback(null);
    try {
      const res = await serverFetch("/api/qf/tushare-token/test", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          token: token.trim() || undefined,
          apiUrl: apiUrl.trim() || undefined,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as TushareTestResult;
      setFeedback({
        tone: data.ok ? "ok" : "err",
        text: data.message || (data.ok ? "连接成功" : "连接测试失败"),
      });
    } catch {
      setFeedback({ tone: "err", text: "测试请求失败，请检查网络或代理地址" });
    } finally {
      setTesting(false);
    }
  };

  const urlChanged = (apiUrl.trim() || DEFAULT_API_URL) !== status.apiUrl;
  const canSave = (Boolean(token.trim()) || (status.configured && urlChanged)) && !saving && !testing;
  const canTest = (status.configured || Boolean(token.trim())) && !saving && !testing;

  return (
    <SettingsGroup label="金融行情数据源" block="qf-tushare-token">
      <SettingsRows>
        <div className="flex flex-col gap-3 px-4 py-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-[14px] font-medium text-ink">
              <Database size={16} aria-hidden="true" className="text-accent" />
              <span>Tushare Pro Token</span>
            </div>
            {status.configured ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/12 px-2.5 py-0.5 text-[12px] font-medium text-emerald-600 dark:text-emerald-400">
                <CheckCircle2 size={13} aria-hidden="true" />
                已配置{status.last4 ? ` · 尾号 ${status.last4}` : ""}
              </span>
            ) : (
              <span className="rounded-full bg-ink/[0.06] px-2.5 py-0.5 text-[12px] text-ink-secondary">
                未配置
              </span>
            )}
          </div>

          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <div className="relative flex-1">
              <KeyRound
                size={14}
                aria-hidden="true"
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-tertiary"
              />
              <input
                type={revealed ? "text" : "password"}
                value={token}
                onChange={(e) => setToken(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && canSave) void submitSave();
                }}
                placeholder={status.configured ? "输入新 Token 以更新" : "请输入 TUSHARE_TOKEN"}
                aria-label="Tushare Pro Token"
                autoComplete="off"
                spellCheck={false}
                className="h-9 w-full rounded-lg border border-hairline bg-inset pl-9 pr-9 text-[13px] text-ink placeholder:text-ink-tertiary focus:border-accent focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setRevealed((v) => !v)}
                aria-label={revealed ? "隐藏 Token" : "显示 Token"}
                className="absolute right-2 top-1/2 flex size-6 -translate-y-1/2 cursor-pointer items-center justify-center rounded text-ink-tertiary hover:text-ink"
              >
                {revealed ? <EyeOff size={14} /> : <Eye size={14} />}
              </button>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={!canSave}
                onClick={() => void submitSave()}
                className="h-9 cursor-pointer rounded-lg bg-accent px-4 text-[13px] font-medium text-accent-ink transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
              >
                {saving ? "保存中…" : "保存"}
              </button>
              <button
                type="button"
                disabled={!canTest}
                onClick={() => void runTest()}
                className="flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-hairline px-3 text-[12.5px] font-medium text-ink transition-colors hover:bg-raised disabled:cursor-not-allowed disabled:opacity-45"
              >
                {testing ? (
                  <Loader2 size={14} aria-hidden="true" className="animate-spin" />
                ) : (
                  <PlugZap size={14} aria-hidden="true" className="text-accent" />
                )}
                <span>{testing ? "测试中…" : "测试连通"}</span>
              </button>
              {status.configured && (
                <button
                  type="button"
                  disabled={saving || testing}
                  onClick={() => void submitSave({ clear: true })}
                  aria-label="清除 Tushare Token"
                  className="flex h-9 cursor-pointer items-center gap-1 rounded-lg border border-hairline px-2.5 text-[12.5px] text-ink-secondary hover:bg-raised hover:text-ink disabled:opacity-45"
                >
                  <Trash2 size={14} aria-hidden="true" />
                  <span>清除</span>
                </button>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] leading-5 text-ink-tertiary">
            <span>前往 Tushare Pro（tushare.pro）个人中心接口 TOKEN 获取</span>
            <button
              type="button"
              onClick={() => setShowAdvancedUrl((v) => !v)}
              className="inline-flex cursor-pointer items-center gap-1 text-[12px] text-ink-secondary hover:text-ink"
            >
              <span>自定义网关地址</span>
              <ChevronDown size={13} className={`transition-transform ${showAdvancedUrl ? "rotate-180" : ""}`} />
            </button>
          </div>

          {showAdvancedUrl && (
            <div className="relative">
              <Globe
                size={14}
                aria-hidden="true"
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-tertiary"
              />
              <input
                type="url"
                value={apiUrl}
                onChange={(e) => setApiUrl(e.target.value)}
                placeholder={`可选代理网关（默认 ${DEFAULT_API_URL}）`}
                aria-label="Tushare 自定义网关地址"
                autoComplete="off"
                spellCheck={false}
                className="h-9 w-full rounded-lg border border-hairline bg-inset pl-9 pr-3 text-[12.5px] text-ink placeholder:text-ink-tertiary focus:border-accent focus:outline-none"
              />
            </div>
          )}

          {feedback && (
            <p
              role="status"
              className={`text-[12.5px] leading-5 ${
                feedback.tone === "ok"
                  ? "text-emerald-600 dark:text-emerald-400"
                  : "text-danger"
              }`}
            >
              {feedback.text}
            </p>
          )}
        </div>
      </SettingsRows>
    </SettingsGroup>
  );
}
