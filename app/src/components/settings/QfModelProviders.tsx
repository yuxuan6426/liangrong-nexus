import { useMemo, useState } from "react";
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  DownloadCloud,
  Eye,
  EyeOff,
  KeyRound,
  Link2,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api, type InstanceInfo } from "@/state/store";
import { sameFields, useStoreActions, useStoreDispatch, useStoreSelector } from "@/state/store-select";
import { serverFetch } from "@/lib/relay-server";
import { engineDisplayName } from "@/lib/engine-name";
import { cn } from "@/lib/cn";
import {
  QF_PROVIDER_PRESETS,
  compatInstances,
  customCompatInstances,
  isConfiguredCompat,
  isLocalNetworkUrl,
  matchPresetInstance,
  parseModelIdList,
  type CompatInstance,
  type QfProviderPreset,
} from "@/lib/qf-providers";
import { SettingsGroup, SettingsRows, StatusDot } from "../SettingsPrimitives";

interface ProbedModel {
  id: string;
  label: string;
  ownedBy?: string;
}

interface ProbeResponse {
  ok: boolean;
  models?: ProbedModel[];
  count?: number;
  error?: string;
}

interface UpsertResponse {
  instanceId?: string;
  instances?: InstanceInfo[];
  error?: string;
}

interface ApplyDefaultResponse {
  ok?: boolean;
  updatedBots?: number;
  skippedBusy?: number;
  selection?: { instanceId: string; model: string };
  error?: string;
}

function modelOptionsFor(instance: CompatInstance | undefined, selectedModels: string[], probedModels: ProbedModel[]): string[] {
  const fromInstance = (instance?.models.options ?? []).map((o) => o.id);
  const fromProbed = probedModels.map((m) => m.id);
  return [...new Set([...selectedModels, ...fromInstance, ...fromProbed].filter(Boolean))];
}

function ProviderEditorPanel({
  preset,
  instance,
  isNewCustom = false,
  onSaved,
  onDeleted,
}: {
  preset?: QfProviderPreset;
  instance?: CompatInstance;
  isNewCustom?: boolean;
  onSaved?: (instanceId: string) => void;
  onDeleted?: () => void;
}) {
  const { bots } = useStoreSelector((s) => ({ bots: s.bots }), sameFields);
  const defaultModelSelection = bots[0]?.modelSelection;
  const dispatch = useStoreDispatch();
  const { refreshInstances } = useStoreActions();

  const initialUrl = instance?.url || preset?.defaultUrl || "";
  const [displayName, setDisplayName] = useState(instance?.displayName || preset?.name || "");
  const [url, setUrl] = useState(initialUrl);
  const [apiKey, setApiKey] = useState("");
  const [revealed, setRevealed] = useState(false);
  const [catalog, setCatalog] = useState<"ollama" | "lmstudio" | undefined>(
    instance?.serverKind === "ollama" ? "ollama" : preset?.defaultCatalog,
  );
  const [selectedModels, setSelectedModels] = useState<string[]>(instance?.managedModels ?? []);
  const [manualInput, setManualInput] = useState("");

  const [probing, setProbing] = useState(false);
  const [probedModels, setProbedModels] = useState<ProbedModel[]>([]);
  const [probeFilter, setProbeFilter] = useState("");
  const [probeError, setProbeError] = useState<string | null>(null);
  const [probeNote, setProbeNote] = useState<string | null>(null);

  const [saving, setSaving] = useState(false);
  const [applying, setApplying] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: "ok" | "err"; text: string } | null>(null);

  const availableModels = useMemo(
    () => modelOptionsFor(instance, selectedModels, probedModels),
    [instance, selectedModels, probedModels],
  );
  const [applyModel, setApplyModel] = useState<string>(
    (defaultModelSelection?.instanceId === instance?.instanceId ? defaultModelSelection?.model : "") ||
      instance?.managedModels?.[0] ||
      instance?.models.default ||
      "",
  );
  const effectiveApplyModel =
    (applyModel && availableModels.includes(applyModel) ? applyModel : availableModels[0]) || "";

  const isLocal = preset?.keyOptional || isLocalNetworkUrl(url);
  const configured = isConfiguredCompat(instance);
  const canDelete = Boolean(instance && instance.instanceId.startsWith("openai-compat-"));
  const usedByBots = instance
    ? bots.filter((b) => b.modelSelection.instanceId === instance.instanceId).length
    : 0;

  const filteredProbed = useMemo(() => {
    const q = probeFilter.trim().toLowerCase();
    if (!q) return probedModels;
    return probedModels.filter((m) => m.id.toLowerCase().includes(q) || m.label.toLowerCase().includes(q));
  }, [probedModels, probeFilter]);

  const addManualModels = () => {
    const ids = parseModelIdList(manualInput);
    if (!ids.length) return;
    setSelectedModels((prev) => [...new Set([...prev, ...ids])].slice(0, 64));
    if (!applyModel) setApplyModel(ids[0]!);
    setManualInput("");
  };

  const toggleModel = (id: string) => {
    setSelectedModels((prev) => {
      if (prev.includes(id)) return prev.filter((item) => item !== id);
      if (prev.length >= 64) return prev;
      return [...prev, id];
    });
    if (!applyModel) setApplyModel(id);
  };

  const handleProbe = async () => {
    if (probing) return;
    setProbing(true);
    setProbeError(null);
    setProbeNote(null);
    try {
      const res = await serverFetch("/api/qf/probe-models", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          url: url.trim(),
          ...(apiKey.trim() ? { key: apiKey.trim() } : {}),
          ...(instance?.instanceId ? { instanceId: instance.instanceId } : {}),
          ...(catalog ? { catalog } : {}),
        }),
      });
      const data = (await res.json()) as ProbeResponse;
      if (!data.ok || !data.models) {
        setProbeError(data.error || "未能拉取模型列表，请检查地址与密钥或手动填写模型 ID。");
        setProbedModels([]);
      } else {
        setProbedModels(data.models);
        setProbeNote(`已从平台拉取 ${data.count ?? data.models.length} 个可用模型，勾选需要的模型或留空自动全量加载。`);
        if (!applyModel && data.models[0]) setApplyModel(data.models[0].id);
      }
    } catch {
      setProbeError("请求探测接口失败，请确认本地服务正常运行。");
    } finally {
      setProbing(false);
    }
  };

  const handleSave = async () => {
    if (saving) return;
    const finalName = (displayName || preset?.name || "").trim();
    const finalUrl = url.trim();
    if (!finalName) {
      setFeedback({ tone: "err", text: "请先填写平台名称。" });
      return;
    }
    if (!finalUrl) {
      setFeedback({ tone: "err", text: "请先填写接口地址（Base URL）。" });
      return;
    }
    // Include any pending typed model ID in manualInput automatically on Save
    const pendingIds = parseModelIdList(manualInput);
    const mergedModels = [...new Set([...selectedModels, ...pendingIds])].slice(0, 64);
    if (pendingIds.length) {
      setSelectedModels(mergedModels);
      setManualInput("");
    }

    setSaving(true);
    setFeedback(null);
    try {
      const res = await serverFetch("/api/qf/providers", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          ...(instance?.instanceId ? { instanceId: instance.instanceId } : {}),
          displayName: finalName,
          url: finalUrl,
          ...(apiKey.trim() ? { key: apiKey.trim() } : {}),
          models: mergedModels,
          ...(catalog ? { catalog } : {}),
        }),
      });
      const data = (await res.json()) as UpsertResponse;
      if (!res.ok || data.error) {
        setFeedback({ tone: "err", text: data.error || "保存失败，请检查接口地址与密钥。" });
        return;
      }
      if (Array.isArray(data.instances)) {
        dispatch({ type: "instances", instances: data.instances });
      } else {
        await refreshInstances({ reportErrors: false });
      }
      setApiKey("");
      if (!applyModel && mergedModels[0]) setApplyModel(mergedModels[0]);
      setFeedback({ tone: "ok", text: "已保存接入配置并同步模型列表。" });
      if (data.instanceId) onSaved?.(data.instanceId);
    } catch {
      setFeedback({ tone: "err", text: "网络请求异常，请稍后重试。" });
    } finally {
      setSaving(false);
    }
  };

  const handleApplyDefault = async () => {
    if (!instance || !effectiveApplyModel || applying) return;
    setApplying(true);
    setFeedback(null);
    try {
      const res = await serverFetch("/api/qf/apply-default-model", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          instanceId: instance.instanceId,
          model: effectiveApplyModel,
        }),
      });
      const data = (await res.json()) as ApplyDefaultResponse;
      if (!res.ok || !data.ok) {
        setFeedback({ tone: "err", text: data.error || "应用默认模型失败。" });
        return;
      }
      const updated = data.updatedBots ?? 0;
      const skipped = data.skippedBusy ?? 0;
      setFeedback({
        tone: "ok",
        text:
          skipped > 0
            ? `已设为全局默认，同步更新 ${updated} 个角色（${skipped} 个忙碌角色将在本轮后生效）。`
            : `已将 ${effectiveApplyModel} 设为全部 ${updated} 个角色的默认模型。`,
      });
    } catch {
      setFeedback({ tone: "err", text: "应用默认模型失败，请重试。" });
    } finally {
      setApplying(false);
    }
  };

  const handleDelete = async () => {
    if (!instance || !canDelete || deleting) return;
    setDeleting(true);
    setFeedback(null);
    try {
      const result = (await api(`/api/instances/${encodeURIComponent(instance.instanceId)}`, {
        method: "DELETE",
      })) as { instances?: InstanceInfo[] };
      if (Array.isArray(result?.instances)) {
        dispatch({ type: "instances", instances: result.instances });
      } else {
        await refreshInstances({ reportErrors: false });
      }
      onDeleted?.();
    } catch (err) {
      setFeedback({
        tone: "err",
        text: err instanceof Error ? err.message : "移除失败，请先将角色切换到其他模型后再移除。",
      });
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="flex flex-col gap-3 border-t border-hairline/40 bg-inset/35 px-4 py-4">
      {preset?.hint && <p className="text-[12px] leading-5 text-ink-secondary">{preset.hint}</p>}

      {preset?.quickUrls && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[12px] text-ink-tertiary">常用地址：</span>
          {preset.quickUrls.map((item) => (
            <button
              key={item.label}
              type="button"
              onClick={() => {
                setUrl(item.url);
                setCatalog(item.catalog);
                setProbeError(null);
              }}
              className={cn(
                "cursor-pointer rounded-full border px-2.5 py-0.5 text-[12px] transition-colors",
                url.trim().replace(/\/+$/, "") === item.url
                  ? "border-accent/60 bg-accent/10 font-medium text-accent"
                  : "border-hairline bg-panel text-ink-secondary hover:border-accent/40 hover:text-ink",
              )}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}

      {isNewCustom && (
        <label className="flex flex-col gap-1">
          <span className="text-[12px] font-medium text-ink-secondary">平台名称</span>
          <input
            type="text"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder="例如：自建 One-API / 校内算力网关"
            spellCheck={false}
            className="h-9 w-full rounded-lg border border-hairline bg-inset px-3 text-[13px] text-ink placeholder:text-ink-tertiary focus:border-accent focus:outline-none"
          />
        </label>
      )}

      <div className="grid gap-2.5 sm:grid-cols-2">
        <label className="flex flex-col gap-1">
          <span className="text-[12px] font-medium text-ink-secondary">接口地址（Base URL）</span>
          <div className="relative">
            <Link2
              size={14}
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-tertiary"
            />
            <input
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://api.example.com/v1"
              spellCheck={false}
              className="h-9 w-full rounded-lg border border-hairline bg-inset pl-9 pr-3 font-mono text-[12.5px] text-ink placeholder:font-sans placeholder:text-ink-tertiary focus:border-accent focus:outline-none"
            />
          </div>
        </label>

        <label className="flex flex-col gap-1">
          <span className="text-[12px] font-medium text-ink-secondary">
            API Key {isLocal ? "（本地可留空）" : ""}
          </span>
          <div className="relative">
            <KeyRound
              size={14}
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-tertiary"
            />
            <input
              type={revealed ? "text" : "password"}
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={
                configured
                  ? "已保存（输入新密钥以替换）"
                  : isLocal
                    ? "本地免鉴权时可留空"
                    : "请输入平台 API Key"
              }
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
        </label>
      </div>

      {/* Model ID management: fetch live /models + manual input */}
      <div className="flex flex-col gap-2 rounded-xl border border-hairline/60 bg-panel/70 p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[12.5px] font-medium text-ink">
            模型列表（拉取选择或手动填写模型 ID）
          </span>
          <button
            type="button"
            disabled={probing || !url.trim()}
            onClick={() => void handleProbe()}
            className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-accent/45 bg-accent/8 px-3 text-[12.5px] font-medium text-accent transition-colors hover:bg-accent/15 disabled:cursor-not-allowed disabled:opacity-45"
          >
            {probing ? (
              <Loader2 size={13} className="animate-spin" />
            ) : (
              <DownloadCloud size={13} />
            )}
            <span>{probing ? "正在拉取…" : "拉取模型列表"}</span>
          </button>
        </div>

        {/* Manual model ID entry */}
        <div className="flex gap-2">
          <input
            type="text"
            value={manualInput}
            onChange={(e) => setManualInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                addManualModels();
              }
            }}
            placeholder={
              preset?.sampleModels
                ? `手动填写模型 ID，如：${preset.sampleModels}`
                : "手动填写模型 ID（支持逗号分隔）"
            }
            spellCheck={false}
            className="h-8 flex-1 rounded-lg border border-hairline bg-inset px-2.5 font-mono text-[12.5px] text-ink placeholder:font-sans placeholder:text-ink-tertiary focus:border-accent focus:outline-none"
          />
          <button
            type="button"
            disabled={!manualInput.trim()}
            onClick={addManualModels}
            className="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1 rounded-lg border border-hairline bg-inset px-3 text-[12.5px] text-ink hover:bg-raised disabled:cursor-not-allowed disabled:opacity-45"
          >
            <Plus size={13} />
            <span>添加</span>
          </button>
        </div>

        {/* Selected model pills */}
        {selectedModels.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
            {selectedModels.map((id) => (
              <span
                key={id}
                className="inline-flex items-center gap-1 rounded-md border border-accent/30 bg-accent/10 px-2 py-0.5 font-mono text-[12px] text-accent"
              >
                <span className="max-w-[260px] truncate" title={id}>
                  {id}
                </span>
                <button
                  type="button"
                  onClick={() => toggleModel(id)}
                  aria-label={`移除 ${id}`}
                  className="cursor-pointer rounded p-0.5 hover:bg-accent/20"
                >
                  <X size={11} />
                </button>
              </span>
            ))}
            <button
              type="button"
              onClick={() => setSelectedModels([])}
              className="ml-1 cursor-pointer text-[11.5px] text-ink-tertiary hover:text-ink"
            >
              清空已选
            </button>
          </div>
        ) : (
          <p className="text-[11.5px] leading-4 text-ink-tertiary">
            未指定特定模型时，保存后将自动同步该平台接口返回的全部模型。
          </p>
        )}

        {probeError && (
          <p role="alert" className="text-[12px] leading-5 text-danger">
            {probeError}
          </p>
        )}

        {probeNote && probedModels.length > 0 && (
          <div className="mt-1 flex flex-col gap-2 border-t border-hairline/50 pt-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[12px] text-emerald-600 dark:text-emerald-400">{probeNote}</span>
              <div className="relative w-full sm:w-52">
                <Search
                  size={13}
                  aria-hidden="true"
                  className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-tertiary"
                />
                <input
                  type="text"
                  value={probeFilter}
                  onChange={(e) => setProbeFilter(e.target.value)}
                  placeholder="搜索模型 ID…"
                  spellCheck={false}
                  className="h-7 w-full rounded-md border border-hairline bg-inset pl-7 pr-2.5 text-[12px] text-ink placeholder:text-ink-tertiary focus:border-accent focus:outline-none"
                />
              </div>
            </div>

            <div className="grid max-h-48 grid-cols-1 gap-1 overflow-y-auto pr-1 sm:grid-cols-2">
              {filteredProbed.slice(0, 120).map((m) => {
                const picked = selectedModels.includes(m.id);
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => toggleModel(m.id)}
                    title={m.id}
                    className={cn(
                      "flex cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-1.5 text-left text-[12px] transition-colors",
                      picked
                        ? "border-accent/55 bg-accent/10 text-accent"
                        : "border-hairline/60 bg-inset/60 text-ink hover:border-accent/35 hover:bg-raised/60",
                    )}
                  >
                    <span
                      className={cn(
                        "flex size-3.5 shrink-0 items-center justify-center rounded border",
                        picked ? "border-accent bg-accent text-accent-ink" : "border-ink-tertiary/50",
                      )}
                    >
                      {picked && <Check size={10} strokeWidth={3} />}
                    </span>
                    <span className="min-w-0 flex-1 truncate font-mono">{m.id}</span>
                  </button>
                );
              })}
              {filteredProbed.length === 0 && (
                <p className="col-span-full py-2 text-center text-[12px] text-ink-tertiary">
                  无匹配模型，可直接在上方输入框手动添加
                </p>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Primary actions row */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={saving}
            onClick={() => void handleSave()}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg bg-accent px-4 text-[13px] font-medium text-accent-ink transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
          >
            {saving && <Loader2 size={13} className="animate-spin" />}
            <span>{saving ? "保存中…" : configured ? "保存更新" : "保存接入"}</span>
          </button>

          {canDelete && (
            <button
              type="button"
              disabled={deleting || usedByBots > 0}
              title={usedByBots > 0 ? `当前有 ${usedByBots} 个角色正在使用，请先切换默认模型后再移除` : "移除该接入平台"}
              onClick={() => void handleDelete()}
              className="inline-flex h-9 cursor-pointer items-center gap-1 rounded-lg border border-hairline px-3 text-[12.5px] text-ink-secondary hover:border-danger/40 hover:bg-danger/10 hover:text-danger disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Trash2 size={13} />
              <span>{deleting ? "移除中…" : "移除"}</span>
            </button>
          )}
        </div>

        {/* One-click apply to all 4 roles */}
        {configured && availableModels.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={effectiveApplyModel}
              onChange={(e) => setApplyModel(e.target.value)}
              aria-label="选择要设为默认的模型"
              className="h-9 max-w-[220px] rounded-lg border border-hairline bg-inset px-2.5 font-mono text-[12px] text-ink focus:border-accent focus:outline-none"
            >
              {availableModels.map((id) => (
                <option key={id} value={id}>
                  {id}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={applying || !effectiveApplyModel}
              onClick={() => void handleApplyDefault()}
              className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-accent/50 bg-panel px-3 text-[12.5px] font-medium text-accent transition-colors hover:bg-accent/10 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {applying ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />}
              <span>设为全部角色默认</span>
            </button>
          </div>
        )}
      </div>

      {feedback && (
        <p
          role="status"
          className={cn(
            "text-[12.5px] leading-5",
            feedback.tone === "ok" ? "text-emerald-600 dark:text-emerald-400" : "text-danger",
          )}
        >
          {feedback.text}
        </p>
      )}
    </div>
  );
}

export function QfModelProviders() {
  const { instances, bots } = useStoreSelector(
    (s) => ({ instances: s.instances, bots: s.bots }),
    sameFields,
  );
  const defaultModelSelection = bots[0]?.modelSelection;
  const { refreshInstances } = useStoreActions();
  const [openedId, setOpenedId] = useState<string | null>(null);
  const [addingCustom, setAddingCustom] = useState(false);
  const [refreshingAll, setRefreshingAll] = useState(false);

  const compats = useMemo(() => compatInstances(instances), [instances]);
  const customs = useMemo(() => customCompatInstances(compats), [compats]);
  const activeInstance = compats.find((inst) => inst.instanceId === defaultModelSelection?.instanceId);
  const activeModelDisplay = defaultModelSelection?.model
    ? (activeInstance?.models.options.find((opt) => opt.id === defaultModelSelection.model)?.label ?? defaultModelSelection.model)
    : "";

  const handleRefreshAll = async () => {
    if (refreshingAll) return;
    setRefreshingAll(true);
    try {
      await refreshInstances({ reportErrors: false });
    } finally {
      setRefreshingAll(false);
    }
  };

  return (
    <div className="flex flex-col gap-6" data-qf-model-providers="">
      {/* Current workspace default model bar */}
      <SettingsGroup
        label="当前默认模型"
        block="qf-default-model"
        actions={
          <button
            type="button"
            disabled={refreshingAll}
            onClick={() => void handleRefreshAll()}
            className="settings-quiet inline-flex cursor-pointer items-center gap-1 disabled:opacity-45"
          >
            <RefreshCw size={12} className={cn(refreshingAll && "animate-spin")} />
            <span>{refreshingAll ? "检测中…" : "重新检测"}</span>
          </button>
        }
      >
        <SettingsRows>
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
            <div className="flex min-w-0 items-center gap-2.5">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-accent/12 text-accent">
                <Sparkles size={16} />
              </span>
              <div className="min-w-0">
                <div className="truncate text-[14px] font-medium text-ink">
                  {activeModelDisplay
                    ? `${activeInstance ? engineDisplayName(activeInstance) : "已接入平台"} · ${activeModelDisplay}`
                    : "尚未指定默认模型"}
                </div>
                <div className="truncate text-[12px] text-ink-secondary">
                  {activeInstance?.url || "在下方任选本地或国内官方平台填入 API Key 并保存"}
                </div>
              </div>
            </div>
            {activeInstance && isConfiguredCompat(activeInstance) ? (
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-500/12 px-2.5 py-0.5 text-[12px] font-medium text-emerald-600 dark:text-emerald-400">
                <CheckCircle2 size={13} />
                已就绪
              </span>
            ) : (
              <span className="shrink-0 rounded-full bg-ink/[0.06] px-2.5 py-0.5 text-[12px] text-ink-secondary">
                待配置
              </span>
            )}
          </div>
        </SettingsRows>
      </SettingsGroup>

      {/* Full 13-platform Local + Domestic Official Open Platform Matrix */}
      <SettingsGroup
        label="模型接入平台（本地与国内官方）"
        description="支持填入接口地址（Base URL）与 API Key，并支持实时拉取平台模型 ID 勾选或手动填写模型名"
        block="qf-domestic-matrix"
      >
        <SettingsRows>
          {QF_PROVIDER_PRESETS.map((preset) => {
            const matched = matchPresetInstance(preset, compats);
            const ready = isConfiguredCompat(matched);
            const isDefault = Boolean(matched && defaultModelSelection?.instanceId === matched.instanceId);
            const open = openedId === preset.id;
            const modelCount = matched?.managedModels?.length || matched?.models.options.length || 0;

            return (
              <div key={preset.id} data-qf-provider={preset.id}>
                <div className="flex items-center gap-3 px-4 py-3">
                  <span
                    className={cn(
                      "flex size-8 shrink-0 items-center justify-center rounded-lg text-[13px] font-semibold",
                      preset.accentClass,
                    )}
                  >
                    {preset.monogram}
                  </span>

                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="truncate text-[14px] font-medium text-ink">{preset.name}</span>
                      <span className="rounded bg-ink/[0.05] px-1.5 py-0.5 text-[11px] text-ink-secondary">
                        {preset.badge}
                      </span>
                      {isDefault && (
                        <span className="rounded bg-accent/12 px-1.5 py-0.5 text-[11px] font-medium text-accent">
                          当前默认
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 truncate text-[12.5px] text-ink-secondary">
                      <StatusDot tone={ready ? "success" : null} />
                      {ready
                        ? `已接入 · ${modelCount > 0 ? `${modelCount} 个模型` : "自动目录"}`
                        : preset.defaultUrl.replace(/^https?:\/\//, "")}
                    </div>
                  </div>

                  <button
                    type="button"
                    aria-expanded={open}
                    onClick={() => setOpenedId(open ? null : preset.id)}
                    className="ui-button inline-flex shrink-0 cursor-pointer items-center gap-1"
                  >
                    <span>{open ? "收起" : ready ? "管理" : "配置"}</span>
                    {open ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                  </button>
                </div>

                {open && (
                  <ProviderEditorPanel
                    preset={preset}
                    instance={matched}
                    onDeleted={() => setOpenedId(null)}
                  />
                )}
              </div>
            );
          })}
        </SettingsRows>
      </SettingsGroup>

      {/* Custom OpenAI-compatible Endpoints */}
      <SettingsGroup
        label="自定义 OpenAI 兼容接口"
        description="接入校内算力节点、One-API / New-API / LiteLLM 或其他支持 OpenAI 协议的模型服务"
        block="qf-custom-endpoints"
        actions={
          <button
            type="button"
            onClick={() => {
              setAddingCustom((v) => !v);
              setOpenedId(null);
            }}
            className="settings-quiet inline-flex cursor-pointer items-center gap-1"
          >
            <Plus size={13} />
            <span>{addingCustom ? "收起表单" : "添加自定义接口"}</span>
          </button>
        }
      >
        <SettingsRows>
          {customs.map((inst) => {
            const ready = isConfiguredCompat(inst);
            const isDefault = defaultModelSelection?.instanceId === inst.instanceId;
            const open = openedId === inst.instanceId;
            const modelCount = inst.managedModels?.length || inst.models.options.length || 0;
            return (
              <div key={inst.instanceId} data-qf-custom-provider={inst.instanceId}>
                <div className="flex items-center gap-3 px-4 py-3">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-accent/10 text-[12px] font-semibold text-accent">
                    API
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="truncate text-[14px] font-medium text-ink">{inst.displayName}</span>
                      {isDefault && (
                        <span className="rounded bg-accent/12 px-1.5 py-0.5 text-[11px] font-medium text-accent">
                          当前默认
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 truncate text-[12.5px] text-ink-secondary">
                      <StatusDot tone={ready ? "success" : null} />
                      {inst.url} · {modelCount} 个模型
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-expanded={open}
                    onClick={() => setOpenedId(open ? null : inst.instanceId)}
                    className="ui-button inline-flex shrink-0 cursor-pointer items-center gap-1"
                  >
                    <span>{open ? "收起" : "管理"}</span>
                    {open ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                  </button>
                </div>
                {open && (
                  <ProviderEditorPanel
                    instance={inst}
                    onDeleted={() => setOpenedId(null)}
                  />
                )}
              </div>
            );
          })}

          {addingCustom && (
            <ProviderEditorPanel
              isNewCustom
              onSaved={(newId) => {
                setAddingCustom(false);
                setOpenedId(newId);
              }}
            />
          )}

          {customs.length === 0 && !addingCustom && (
            <div className="flex items-center justify-between gap-3 px-4 py-3">
              <span className="text-[13px] text-ink-secondary">
                尚未添加其他自定义兼容接口
              </span>
              <button
                type="button"
                onClick={() => setAddingCustom(true)}
                className="ui-button inline-flex shrink-0 cursor-pointer items-center gap-1"
              >
                <Plus size={13} />
                <span>添加自定义接口</span>
              </button>
            </div>
          )}
        </SettingsRows>
      </SettingsGroup>
    </div>
  );
}
