import { useEffect, useState } from "react";
import { CheckCircle2, Cpu, Eye, EyeOff, KeyRound, Loader2, PlugZap, Trash2 } from "lucide-react";
import { serverFetch } from "@/lib/relay-server";
import { SettingsGroup, SettingsRows } from "../SettingsPrimitives";

interface QuantumKeyStatus {
  configured: boolean;
  last4?: string;
}

interface TianyanMachineBrief {
  machineName: string;
  status: string;
  statusLabel: string;
  billingLabel: string;
}

interface QuantumTestResult {
  ok: boolean;
  message: string;
  totalMachines?: number;
  runningCount?: number;
  machines?: TianyanMachineBrief[];
}

export function QfQuantumKeyCard() {
  const [status, setStatus] = useState<QuantumKeyStatus>({ configured: false });
  const [value, setValue] = useState("");
  const [revealed, setRevealed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [machines, setMachines] = useState<TianyanMachineBrief[]>([]);
  const [feedback, setFeedback] = useState<{ tone: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    let alive = true;
    void serverFetch("/api/qf/quantum-key")
      .then((res) => (res.ok ? res.json() : null))
      .then((data: QuantumKeyStatus | null) => {
        if (alive && data) setStatus(data);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  const submit = async (nextKey: string) => {
    setSaving(true);
    setFeedback(null);
    setMachines([]);
    try {
      const res = await serverFetch("/api/qf/quantum-key", {
        method: "PUT",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ apiKey: nextKey }),
      });
      if (!res.ok) throw new Error("save failed");
      const updated = (await res.json()) as QuantumKeyStatus;
      setStatus(updated);
      setValue("");
      setFeedback({
        tone: "ok",
        text: updated.configured ? "已保存" : "已清除",
      });
    } catch {
      setFeedback({ tone: "err", text: "保存失败，请重试" });
    } finally {
      setSaving(false);
    }
  };

  const runTest = async () => {
    setTesting(true);
    setFeedback(null);
    setMachines([]);
    try {
      const res = await serverFetch("/api/qf/quantum-key/test", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ apiKey: value.trim() || undefined }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as QuantumTestResult;
      if (data.ok) {
        setFeedback({ tone: "ok", text: data.message });
        setMachines((data.machines ?? []).slice(0, 12));
      } else {
        setFeedback({ tone: "err", text: data.message || "连接测试失败" });
      }
    } catch {
      setFeedback({ tone: "err", text: "测试请求失败，请检查网络连接" });
    } finally {
      setTesting(false);
    }
  };

  const canTest = (status.configured || Boolean(value.trim())) && !saving && !testing;

  return (
    <SettingsGroup label="中电信量子云平台" block="qf-tianyan-key">
      <SettingsRows>
        <div className="flex flex-col gap-3 px-4 py-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-[14px] font-medium text-ink">
              <Cpu size={16} aria-hidden="true" className="text-accent" />
              <span>天衍连接密钥</span>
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
                value={value}
                onChange={(e) => setValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && value.trim() && !saving) void submit(value);
                }}
                placeholder={status.configured ? "输入新密钥以更新" : "请输入天衍平台连接密钥"}
                aria-label="天衍连接密钥"
                autoComplete="off"
                spellCheck={false}
                className="h-9 w-full rounded-lg border border-hairline bg-inset pl-9 pr-9 text-[13px] text-ink placeholder:text-ink-tertiary focus:border-accent focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setRevealed((v) => !v)}
                aria-label={revealed ? "隐藏密钥" : "显示密钥"}
                className="absolute right-2 top-1/2 flex size-6 -translate-y-1/2 cursor-pointer items-center justify-center rounded text-ink-tertiary hover:text-ink"
              >
                {revealed ? <EyeOff size={14} /> : <Eye size={14} />}
              </button>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={!value.trim() || saving}
                onClick={() => void submit(value)}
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
                  onClick={() => void submit("")}
                  aria-label="清除密钥"
                  className="flex h-9 cursor-pointer items-center gap-1 rounded-lg border border-hairline px-2.5 text-[12.5px] text-ink-secondary hover:bg-raised hover:text-ink disabled:opacity-45"
                >
                  <Trash2 size={14} aria-hidden="true" />
                  <span>清除</span>
                </button>
              )}
            </div>
          </div>

          <p className="text-[12px] leading-5 text-ink-tertiary">
            前往天衍量子计算云平台（qc.zdxlz.com）个人中心获取
          </p>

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

          {machines.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-0.5">
              {machines.map((m) => (
                <span
                  key={m.machineName}
                  className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11.5px] ${
                    m.status === "running"
                      ? "border-emerald-500/25 bg-emerald-500/8 text-emerald-700 dark:text-emerald-300"
                      : "border-hairline bg-inset text-ink-secondary"
                  }`}
                >
                  <span className="font-mono font-medium">{m.machineName}</span>
                  <span className="opacity-75">{m.statusLabel}</span>
                </span>
              ))}
            </div>
          )}
        </div>
      </SettingsRows>
    </SettingsGroup>
  );
}
