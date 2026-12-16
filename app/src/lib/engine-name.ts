import { en, type LocaleKey } from "@/locales";
import { t } from "@/lib/i18n";
import { QF_PRODUCT_MODE } from "@/lib/qf-product";
import { QF_PROVIDER_PRESETS, isLocalNetworkUrl } from "@/lib/qf-providers";

const DEFAULT_NAME_KEY: Readonly<Record<string, LocaleKey>> = {
  claudeApi: "engines.defaultName.claudeApi",
  chatgpt: "engines.defaultName.chatgpt",
  openaiCompat: "engines.defaultName.openaiCompat",
};

function presetNameForUrl(rawUrl: string | undefined): string | undefined {
  if (!rawUrl) return undefined;
  let host = "";
  try {
    host = new URL(rawUrl).hostname.toLowerCase();
  } catch {
    return undefined;
  }
  if (isLocalNetworkUrl(rawUrl)) return QF_PROVIDER_PRESETS.find((p) => p.id === "local")?.name;
  return QF_PROVIDER_PRESETS.find((p) => p.matchHosts.includes(host))?.name;
}

export function engineDisplayName(instance: { instanceId: string; displayName: string; url?: string }): string {
  const key = Object.hasOwn(DEFAULT_NAME_KEY, instance.instanceId) ? DEFAULT_NAME_KEY[instance.instanceId] : undefined;
  if (QF_PRODUCT_MODE && key === "engines.defaultName.openaiCompat" && instance.displayName === en[key]) {
    return presetNameForUrl(instance.url) ?? "自定义兼容接口";
  }
  return key && instance.displayName === en[key] ? t(key) : instance.displayName;
}
