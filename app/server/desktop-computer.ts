import { userErrorThrown } from "./user-errors.ts";
// "This computer" is the desktop app's own computer, and only the server the app launched may drive it. The app proves
// that by handing the driver connection to that one child over Electron's private utility-process port, which only the
// app's main process can write to and which plain Node never has. No file, environment variable or HTTP route supplies
// it, so a second OpenMausBot server on the same computer (a copy run from source, a demo, a test) never finds this
// computer, even with the app's own record of its driver in reach. A Mac shared with My Cloud goes through lending, not here.
import { THIS_COMPUTER_NOT_READY } from "../shared/your-computer.ts";
import { cuaUnavailableReason, decodeCuaConnection, type LocalComputerConnection } from "./local-computer.ts";
import { whereWorksControl } from "./surface.ts";

export const DESKTOP_COMPUTER_GRANT = "openmausbot:local-computer";

export interface DesktopComputer {
  /** Only ever called with a message from the parent port; true when it was this grant. */
  receive(message: unknown): boolean;
  connection(): LocalComputerConnection | null;
  /** Whether the desktop app has spoken: false on any server it did not launch. */
  granted(): boolean;
  unavailableReason(): string | null;
}

export function createDesktopComputer({
  platform = process.platform,
  decode = decodeCuaConnection,
}: {
  platform?: NodeJS.Platform;
  decode?: typeof decodeCuaConnection;
} = {}): DesktopComputer {
  let record: unknown = null;
  let heard = false;
  return {
    receive(message) {
      if (!message || typeof message !== "object" || Array.isArray(message)) return false;
      const grant = message as Record<string, unknown>;
      if (grant.type !== DESKTOP_COMPUTER_GRANT) return false;
      const connection = grant.connection;
      if (connection !== null && (typeof connection !== "object" || Array.isArray(connection))) {
        throw new Error("invalid local computer grant");
      }
      record = connection;
      heard = true;
      return true;
    },
    // Decoded on every use: a Linux driver is checked again (same binary, live processes) each time, as the file was.
    connection: () => (record ? decode(record, { platform }) : null),
    granted: () => heard,
    unavailableReason: () => (record ? cuaUnavailableReason(record, platform) : null),
  };
}

/** The one this server hears from, if it was launched by the desktop app. */
export const desktopComputer = createDesktopComputer();

/** Why a turn cannot use this computer, in words for the person and the bot alike. */
export function thisComputerNotReady(desktop: DesktopComputer = desktopComputer, platform: NodeJS.Platform = process.platform): string {
  if (!desktop.granted()) {
    return "仅本机量融智枢桌面端可授权控制本机屏幕；当前网页版请直接使用「内置浏览器」访问与操作网页。";
  }
  const reason = desktop.unavailableReason();
  if (!reason) return `${THIS_COMPUTER_NOT_READY}请确认已授予量融智枢桌面端所需系统权限后重启`;
  const permission = platform === "darwin" && /(?:Screen Recording|Accessibility).*required/i.test(reason);
  return `${THIS_COMPUTER_NOT_READY}${reason}${permission ? "。请授予缺失的系统权限后重启应用。" : ""}`;
}

/** Why select_computer cannot pick This computer for `bot`. Without the app's computer (a server the app did not launch,
 * or a driver that is not ready) the Screen panel offers no This computer to choose, so the person hears why instead. */
export function thisComputerSelectRefusal(bot: string, desktop: DesktopComputer = desktopComputer, platform: NodeJS.Platform = process.platform): string {
  return desktop.connection() ? `This computer is not available to ${bot} yet. Ask the person to ${whereWorksControl(bot)}.` : thisComputerNotReady(desktop, platform);
}

export function thisComputerNotReadyError(desktop: DesktopComputer = desktopComputer, platform: NodeJS.Platform = process.platform): Error {
  if (!desktop.granted()) return userErrorThrown("serverError.computer.desktopOnly");
  const reason = desktop.unavailableReason();
  if (!reason) return userErrorThrown("serverError.computer.permissionsThenRestart");
  const permission = platform === "darwin" && /(?:Screen Recording|Accessibility).*required/i.test(reason);
  return userErrorThrown(permission ? "serverError.computer.notReadyMacPermission" : "serverError.computer.notReadyDetail", { reason });
}
