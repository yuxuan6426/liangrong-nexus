import { SKIN_IDS } from "../../shared/app-settings-ids";
import { paintAuroraField } from "./aurora-field";
import { syncBrowserChrome } from "./browser-chrome";
import { landLookAtOnce } from "./look-change";
import { hasPriorRun } from "./prior-run";
import { QF_PRODUCT_MODE } from "./qf-product";
import { windowPrefChanged } from "./window-pref-changes";

export { SKIN_IDS };
export type SkinId = (typeof SKIN_IDS)[number];

export type Skin = {
  id: SkinId;
  name: string;
  tagline: string;
};

export const SKINS: readonly Skin[] = QF_PRODUCT_MODE ? [
  { id: "linen", name: "量融蓝白", tagline: "精密工业网格与光学蓝白双端视觉" },
  { id: "daylight", name: "浅色白昼", tagline: "极简净白，清晰利落" },
  { id: "lagoon", name: "冰蓝科技", tagline: "瓷白配青蓝" },
  { id: "atelier", name: "暖纸雅白", tagline: "柔和纸感浅底" },
  { id: "meadow", name: "清润浅绿", tagline: "白底配松绿" },
  { id: "midnight", name: "深色夜幕", tagline: "经典沉稳暗色" },
  { id: "graphite", name: "石墨钢蓝", tagline: "炭灰配钢蓝" },
  { id: "foundry", name: "暖金暗夜", tagline: "深底配暖金" },
  { id: "dusk", name: "暮色静谧", tagline: "柔和暗梅色调" },
  { id: "pop", name: "明快波普", tagline: "米白配深描边" },
  { id: "halloween", name: "暖橙秋夜", tagline: "暗紫配暖橙" },
  { id: "diwali", name: "靛蓝金辉", tagline: "深靛蓝配明金" },
  { id: "aurora", name: "极光微芒", tagline: "深色极光玻璃" },
  { id: "classic-daylight", name: "经典白昼", tagline: "中性柔和浅灰底色" },
  { id: "classic-midnight", name: "经典夜幕", tagline: "沉稳深邃经典暗色" },
] : [
  { id: "midnight", name: "Midnight", tagline: "The original. Cool and dark." },
  { id: "atelier", name: "Atelier", tagline: "Daylight on paper, warm and quiet." },
  { id: "foundry", name: "Foundry", tagline: "Night shift. Dark, warm, lit in brass." },
  { id: "lagoon", name: "Lagoon", tagline: "Cool daylight. Porcelain and deep teal." },
  { id: "graphite", name: "Graphite", tagline: "Quiet charcoal and softened steel blue." },
  { id: "linen", name: "Linen", tagline: "Clean daylight with a restrained navy accent." },
  { id: "dusk", name: "Dusk", tagline: "Muted plum after dark, calm and low-key." },
  { id: "daylight", name: "Daylight", tagline: "Midnight in reverse. Near-white, ink-black bubbles." },
  { id: "meadow", name: "Meadow", tagline: "Fresh white with a calm green. The MausBot look." },
  { id: "pop", name: "Pop", tagline: "Cream paper, thick ink outlines, hard shadows. Chunky and cheerful." },
  { id: "halloween", name: "Halloween", tagline: "Plum after dark, lit in pumpkin orange. Bats optional." },
  { id: "diwali", name: "Diwali", tagline: "Indigo night, lit in marigold and diya gold. Fireworks optional." },
  { id: "aurora", name: "Aurora", tagline: "Near-black, crossed by a band of green light. Glass on top." },
  { id: "classic-daylight", name: "Classic Daylight", tagline: "Daylight in its earlier colours. Neutral greys and softer ink." },
  { id: "classic-midnight", name: "Classic Midnight", tagline: "Midnight in its earlier colours. A darker page." },
];

/** "system" follows the OS between the light and dark skins below; anything else pins one skin. */
export type SkinChoice = SkinId | "system";
export const THEME_SKINS = { light: QF_PRODUCT_MODE ? "linen" : "daylight", dark: "midnight" } as const satisfies Record<"light" | "dark", SkinId>;

export const DEFAULT_SKIN_CHOICE: SkinChoice = QF_PRODUCT_MODE ? "linen" : "system";
export const PRIOR_INSTALL_SKIN: SkinId = QF_PRODUCT_MODE ? "linen" : "midnight";

const KEY = "omb-skin";
const DARK_QUERY = "(prefers-color-scheme: dark)";

function isSkinId(value: unknown): value is SkinId {
  return SKIN_IDS.includes(value as SkinId);
}

function isSkinChoice(value: unknown): value is SkinChoice {
  return value === "system" || isSkinId(value);
}

function systemPrefersDark(): boolean {
  try {
    return typeof matchMedia === "function" && matchMedia(DARK_QUERY).matches;
  } catch {
    return true;
  }
}

export function resolveSkin(choice: SkinChoice, prefersDark = systemPrefersDark()): SkinId {
  if (choice !== "system") return choice;
  return prefersDark ? THEME_SKINS.dark : THEME_SKINS.light;
}

// With storage blocked the localStorage getter itself throws, and `typeof` alone doesn't shield it.
function getStore(): Storage | undefined {
  try {
    return typeof localStorage === "undefined" ? undefined : localStorage;
  } catch {
    return undefined;
  }
}

export function readSkinChoice(): SkinChoice {
  try {
    const store = getStore();
    const stored = store?.getItem(KEY);
    if (isSkinChoice(stored)) return stored;
    return hasPriorRun(store) ? PRIOR_INSTALL_SKIN : DEFAULT_SKIN_CHOICE;
  } catch {
    return PRIOR_INSTALL_SKIN;
  }
}

export function readSkin(): SkinId {
  return resolveSkin(readSkinChoice());
}

let followingSystem: { query: MediaQueryList; onChange: () => void } | null = null;
const listeners = new Set<() => void>();

export function subscribeSkin(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function changeSkin(id: SkinId): void {
  if (document.documentElement.dataset.skin === id) return;
  landLookAtOnce();
  document.documentElement.dataset.skin = id;
}

function paintSkin(id: SkinId): void {
  changeSkin(id);
  if (id === "aurora") paintAuroraField();
  syncBrowserChrome();
  for (const listener of listeners) listener();
  // On Windows the caption buttons sit in a native overlay the main process paints, out of CSS's reach.
  try {
    void window.ogb?.applySkin?.(id)?.catch(() => undefined);
  } catch {
  }
}

function followSystem(follow: boolean): void {
  if (followingSystem && !follow) {
    followingSystem.query.removeEventListener("change", followingSystem.onChange);
    followingSystem = null;
  }
  if (!follow || followingSystem || typeof matchMedia !== "function") return;
  try {
    const query = matchMedia(DARK_QUERY);
    const onChange = () => paintSkin(resolveSkin("system", query.matches));
    query.addEventListener("change", onChange);
    followingSystem = { query, onChange };
  } catch {
  }
}

/** Wears a skin another page chose, without keeping it as this page's own choice or telling the app (the window's rail
 * wearing the skin of the page beside it). */
export function wearSkin(value: unknown): void {
  if (!isSkinId(value)) return;
  changeSkin(value);
  syncBrowserChrome();
  for (const listener of listeners) listener();
}

export function applySkinChoice(choice: SkinChoice): void {
  try {
    getStore()?.setItem(KEY, choice);
  } catch {
  }
  followSystem(choice === "system");
  paintSkin(resolveSkin(choice));
  windowPrefChanged();
}

export function applySkin(id: SkinId): void {
  applySkinChoice(id);
}
