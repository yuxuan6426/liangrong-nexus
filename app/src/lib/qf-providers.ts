import type { InstanceInfo } from "@/state/store";

export interface LocalQuickUrl {
  label: string;
  url: string;
  catalog?: "ollama" | "lmstudio";
}

export interface QfProviderPreset {
  id: string;
  name: string;
  category: "local" | "domestic" | "aggregator";
  badge: string;
  monogram: string;
  accentClass: string;
  defaultUrl: string;
  matchHosts: readonly string[];
  keyOptional?: boolean;
  defaultCatalog?: "ollama" | "lmstudio";
  quickUrls?: readonly LocalQuickUrl[];
  sampleModels: string;
  hint: string;
}

export const QF_PROVIDER_PRESETS: readonly QfProviderPreset[] = [
  {
    id: "local",
    name: "本地模型 / 本地路由",
    category: "local",
    badge: "本地 / 路由",
    monogram: "本",
    accentClass: "bg-slate-600/12 text-slate-700 dark:text-slate-300",
    defaultUrl: "http://127.0.0.1:11434/v1",
    matchHosts: ["127.0.0.1", "localhost", "::1"],
    keyOptional: true,
    defaultCatalog: "ollama",
    quickUrls: [
      { label: "Ollama (11434)", url: "http://127.0.0.1:11434/v1", catalog: "ollama" },
      { label: "LM Studio (1234)", url: "http://127.0.0.1:1234/v1", catalog: "lmstudio" },
      { label: "vLLM / 本地网关 (8000)", url: "http://127.0.0.1:8000/v1" },
    ],
    sampleModels: "qwen2.5:14b, deepseek-r1:14b",
    hint: "支持 Ollama、LM Studio、vLLM、llama.cpp 或本机/局域网路由，本地无鉴权时密钥可留空",
  },
  {
    id: "bailian",
    name: "阿里云百炼（DashScope）",
    category: "domestic",
    badge: "官方平台",
    monogram: "百",
    accentClass: "bg-orange-500/12 text-orange-600 dark:text-orange-400",
    defaultUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    matchHosts: ["dashscope.aliyuncs.com", "dashscope-intl.aliyuncs.com"],
    sampleModels: "qwen-plus, qwen-max, qwq-plus",
    hint: "阿里云百炼 OpenAI 兼容接口（dashscope.aliyuncs.com）",
  },
  {
    id: "siliconflow",
    name: "硅基流动（SiliconFlow）",
    category: "aggregator",
    badge: "聚合算力",
    monogram: "硅",
    accentClass: "bg-violet-500/12 text-violet-600 dark:text-violet-400",
    defaultUrl: "https://api.siliconflow.cn/v1",
    matchHosts: ["api.siliconflow.cn", "api.siliconflow.com"],
    sampleModels: "Pro/deepseek-ai/DeepSeek-V3, Qwen/Qwen2.5-72B-Instruct",
    hint: "硅基流动开放接口（api.siliconflow.cn），支持在线拉取全量模型 ID",
  },
  {
    id: "deepseek",
    name: "DeepSeek 开放平台",
    category: "domestic",
    badge: "官方平台",
    monogram: "DS",
    accentClass: "bg-blue-600/12 text-blue-600 dark:text-blue-400",
    defaultUrl: "https://api.deepseek.com/v1",
    matchHosts: ["api.deepseek.com"],
    sampleModels: "deepseek-chat, deepseek-reasoner",
    hint: "DeepSeek 官方开放平台（platform.deepseek.com）",
  },
  {
    id: "zhipu",
    name: "智谱 BigModel（GLM）",
    category: "domestic",
    badge: "官方平台",
    monogram: "智",
    accentClass: "bg-indigo-500/12 text-indigo-600 dark:text-indigo-400",
    defaultUrl: "https://open.bigmodel.cn/api/paas/v4",
    matchHosts: ["open.bigmodel.cn"],
    sampleModels: "glm-4-plus, glm-4-air, glm-z1-air",
    hint: "智谱 AI 开放平台（open.bigmodel.cn）",
  },
  {
    id: "moonshot",
    name: "月之暗面 Kimi（Moonshot）",
    category: "domestic",
    badge: "官方平台",
    monogram: "月",
    accentClass: "bg-sky-500/12 text-sky-600 dark:text-sky-400",
    defaultUrl: "https://api.moonshot.cn/v1",
    matchHosts: ["api.moonshot.cn", "api.moonshot.ai"],
    sampleModels: "kimi-k2-0711-preview, moonshot-v1-auto",
    hint: "Moonshot AI 官方开放平台（platform.moonshot.cn）",
  },
  {
    id: "ark",
    name: "火山方舟（豆包 Ark）",
    category: "domestic",
    badge: "官方平台",
    monogram: "豆",
    accentClass: "bg-cyan-500/12 text-cyan-700 dark:text-cyan-400",
    defaultUrl: "https://ark.cn-beijing.volces.com/api/v3",
    matchHosts: ["ark.cn-beijing.volces.com", "ark.ap-southeast.bytepluses.com"],
    sampleModels: "doubao-1-5-pro-32k-250115, ep-xxxxxxxx",
    hint: "火山方舟开放平台（支持标准模型名或自定义推理接入点 ID ep-…）",
  },
  {
    id: "hunyuan",
    name: "腾讯混元（Hunyuan）",
    category: "domestic",
    badge: "官方平台",
    monogram: "混",
    accentClass: "bg-blue-500/12 text-blue-600 dark:text-blue-400",
    defaultUrl: "https://api.hunyuan.cloud.tencent.com/v1",
    matchHosts: ["api.hunyuan.cloud.tencent.com"],
    sampleModels: "hunyuan-turbos-latest, hunyuan-t1-latest",
    hint: "腾讯云混元大模型 OpenAI 兼容接口",
  },
  {
    id: "qianfan",
    name: "百度千帆（Qianfan）",
    category: "domestic",
    badge: "官方平台",
    monogram: "千",
    accentClass: "bg-sky-600/12 text-sky-700 dark:text-sky-400",
    defaultUrl: "https://qianfan.baidubce.com/v2",
    matchHosts: ["qianfan.baidubce.com"],
    sampleModels: "ernie-4.5-turbo-128k, deepseek-v3",
    hint: "百度智能云千帆 ModelBuilder V2 兼容接口",
  },
  {
    id: "spark",
    name: "讯飞星火（Spark）",
    category: "domestic",
    badge: "官方平台",
    monogram: "星",
    accentClass: "bg-teal-500/12 text-teal-600 dark:text-teal-400",
    defaultUrl: "https://spark-api-open.xf-yun.com/v1",
    matchHosts: ["spark-api-open.xf-yun.com"],
    sampleModels: "4.0Ultra, generalv3.5, x1",
    hint: "科大讯飞星火大模型 OpenAI 兼容接口（填入 APIPassword）",
  },
  {
    id: "minimax",
    name: "MiniMax 开放平台",
    category: "domestic",
    badge: "官方平台",
    monogram: "M",
    accentClass: "bg-rose-500/12 text-rose-600 dark:text-rose-400",
    defaultUrl: "https://api.minimaxi.com/v1",
    matchHosts: ["api.minimaxi.com", "api.minimax.chat", "api.minimax.io"],
    sampleModels: "MiniMax-M1, MiniMax-Text-01",
    hint: "MiniMax 国内开放平台 OpenAI 兼容接口（api.minimaxi.com）",
  },
  {
    id: "stepfun",
    name: "阶跃星辰（StepFun）",
    category: "domestic",
    badge: "官方平台",
    monogram: "阶",
    accentClass: "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400",
    defaultUrl: "https://api.stepfun.com/v1",
    matchHosts: ["api.stepfun.com"],
    sampleModels: "step-2-16k, step-1-flash",
    hint: "阶跃星辰开放平台（platform.stepfun.com）",
  },
  {
    id: "yi",
    name: "零一万物（Yi）",
    category: "domestic",
    badge: "官方平台",
    monogram: "零",
    accentClass: "bg-amber-500/12 text-amber-700 dark:text-amber-400",
    defaultUrl: "https://api.lingyiwanwu.com/v1",
    matchHosts: ["api.lingyiwanwu.com"],
    sampleModels: "yi-lightning, yi-large",
    hint: "零一万物开放平台（platform.lingyiwanwu.com）",
  },
];

export type CompatInstance = InstanceInfo & {
  url?: string;
  managedModels?: string[];
  placeholderKey?: boolean;
};

function hostOf(rawUrl: string | undefined): string {
  if (!rawUrl) return "";
  try {
    return new URL(rawUrl).hostname.toLowerCase();
  } catch {
    return "";
  }
}

export function isLocalNetworkUrl(rawUrl: string): boolean {
  const host = hostOf(rawUrl).replace(/^\[|\]$/g, "");
  if (!host) return false;
  return (
    host === "localhost" ||
    host === "127.0.0.1" ||
    host === "::1" ||
    host.endsWith(".local") ||
    /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host)
  );
}

export function compatInstances(instances: readonly InstanceInfo[]): CompatInstance[] {
  return instances.filter((inst): inst is CompatInstance => inst.driverKind === "openai-compat");
}

export function isConfiguredCompat(instance: CompatInstance | undefined): boolean {
  if (!instance) return false;
  return Boolean(instance.url) && instance.snapshot.state === "available";
}

export function matchPresetInstance(
  preset: QfProviderPreset,
  instances: readonly CompatInstance[],
): CompatInstance | undefined {
  for (const inst of instances) {
    const host = hostOf(inst.url);
    if (preset.id === "local") {
      if (inst.url && isLocalNetworkUrl(inst.url)) return inst;
      continue;
    }
    if (host && preset.matchHosts.includes(host)) return inst;
    if (inst.displayName === preset.name) return inst;
  }
  return undefined;
}

export function customCompatInstances(instances: readonly CompatInstance[]): CompatInstance[] {
  const matchedIds = new Set<string>();
  for (const preset of QF_PROVIDER_PRESETS) {
    const hit = matchPresetInstance(preset, instances);
    if (hit) matchedIds.add(hit.instanceId);
  }
  return instances.filter((inst) => !matchedIds.has(inst.instanceId) && Boolean(inst.url));
}

export function parseModelIdList(raw: string): string[] {
  return [...new Set(raw.split(/[,，、\n\r]+/).map((s) => s.trim()).filter(Boolean))];
}
