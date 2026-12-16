export const QF_PRODUCT_MODE = true;
export const QF_BRAND_NAME = "量融智枢";
export const QF_VERSION_LABEL = "2.1.0";
export const QF_TAGLINE = "量子金融智能决策桌面平台";

export const QF_ALLOWED_SETTINGS_PAGES = new Set(["ai", "appearance", "app"]);

/** In product mode, expose only local / domestic OpenAI-compatible model endpoints across settings and pickers. */
export function isQfAllowedInstance(instance: { driverKind: string }): boolean {
  return !QF_PRODUCT_MODE || instance.driverKind === "openai-compat";
}
