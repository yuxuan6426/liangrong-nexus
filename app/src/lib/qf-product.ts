export const QF_PRODUCT_MODE = true;
export const QF_BRAND_NAME = "量融智枢";
export const QF_VERSION_LABEL = "2.3.0";
export const QF_TAGLINE = "量子-经典混合投研与天衍-287 真机审计工作台";
export const QF_BROWSER_ENABLED = true;
export const QF_HIDE_SPONSORS = true;

export const QF_ALLOWED_SETTINGS_PAGES = new Set(["ai", "desktops", "appearance", "app"]);

/** In product mode, expose only local / domestic OpenAI-compatible model endpoints across settings and pickers. */
export function isQfAllowedInstance(instance: { driverKind: string }): boolean {
  return !QF_PRODUCT_MODE || instance.driverKind === "openai-compat";
}
