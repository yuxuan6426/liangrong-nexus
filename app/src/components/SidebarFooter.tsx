import { ChevronDown, ChevronRight, Sparkles } from "lucide-react";
import { useRef } from "react";

import { cn } from "@/lib/cn";
import { Settings } from "lucide-react";
import { QF_BRAND_NAME, QF_PRODUCT_MODE, QF_VERSION_LABEL } from "@/lib/qf-product";
import { t } from "@/lib/i18n";
import type { SidebarDensity } from "@/lib/sidebar-preferences";
import { sameFields, useStoreDispatch, useStoreSelector } from "@/state/store-select";

import { AccountMoveStatus, useAccountMoveLine } from "./AccountMove";
import { CloudRoomCard } from "./CloudRoomCard";
import { CloudUsageCard } from "./CloudUsageMeter";
import { endCloudHowTo, useWorkspacePlace, type WorkspacePlace } from "./DesktopWorkspaceSwitcher";
import { SidebarConnectApps } from "./SidebarConnectApps";
import { SidebarBottomButtons, SidebarFooterNav, useAutomationsNeedYou } from "./SidebarFooterNav";
import { phoneSettingsAction, SidebarPhoneButton } from "./SidebarPhoneButton";
import { StorageNotice } from "./StorageNotice";
import { SidebarProfileMenu, useSimpleAccount, type ArchivedBots } from "./SidebarProfileMenu";
import { SIMPLE_TOP_BUTTON } from "./SidebarSimpleTop";
import { UpdateIndicator } from "./UpdateIndicator";

export function useSimplePlace(): WorkspacePlace {
  const { cloudHome, howTo } = useStoreSelector((state) => ({ cloudHome: state.config?.cloudHome === true, howTo: state.cloudHowTo }), sameFields);
  const dispatch = useStoreDispatch();
  return useWorkspacePlace({ cloudHome, howTo, onMenuClosed: () => endCloudHowTo(dispatch) });
}

export function SidebarPlaceStatus({ place, className }: { place: WorkspacePlace; className?: string }) {
  if (place.error) return <p role="alert" className={cn("text-[12px] text-danger", className)}>{place.error}</p>;
  if (place.waking) return <p role="status" data-cloud-waking className={cn("text-[12px] text-ink-secondary", className)}>{place.waking}</p>;
  return null;
}

function SimpleSkillsButton() {
  const active = useStoreSelector((state) => state.activeView === "skills");
  const dispatch = useStoreDispatch();
  const label = t("sidebar.nav.skills");
  return (
    <button
      type="button"
      data-sidebar-nav="skills"
      aria-pressed={active}
      aria-label={label}
      title={label}
      onClick={() => dispatch({ type: "showSkills" })}
      className={cn(SIMPLE_TOP_BUTTON, active && "bg-raised text-accent-text")}
    >
      <Sparkles size={16} aria-hidden="true" />
    </button>
  );
}

function SimpleSidebarFooter({ owner, archived }: { owner: string | null; archived?: ArchivedBots }) {
  const cloudHome = useStoreSelector((state) => state.config?.cloudHome === true);
  const place = useSimplePlace();
  const account = useSimpleAccount(place, owner, archived);
  const move = useAccountMoveLine(cloudHome);
  const footer = useRef<HTMLDivElement>(null);
  // The move's words open the account menu just below them, where the move's row is.
  const openAccount = () => footer.current?.querySelector("[data-sidebar-account]")?.closest("button")?.click();
  return (
    <div ref={footer} data-sidebar-footer="simple" className="px-4 pb-4 pt-2">
      <CloudRoomCard />
      <CloudUsageCard />
      <SidebarPlaceStatus place={place} className="mb-2 px-1" />
      <StorageNotice className="mb-2 px-1" />
      <AccountMoveStatus kind={move.kind} place={move.place} retry={move.retry} onOpen={openAccount} className="ps-1" />
      <div className="flex items-center gap-2 not-first:mt-2">
        <SidebarProfileMenu simple={account} />
        <SidebarConnectApps />
        <SimpleSkillsButton />
        <UpdateIndicator />
      </div>
    </div>
  );
}

function ToolsFoldButton({ collapsed, alert, onToggle }: { collapsed: boolean; alert: boolean; onToggle?: () => void }) {
  if (!onToggle) return null;
  const label = t(collapsed ? "sidebar.section.expand" : "sidebar.section.collapse", { name: t("sidebar.tools") });
  const Chevron = collapsed ? ChevronRight : ChevronDown;
  return (
    <button
      type="button"
      data-sidebar-tools-fold=""
      data-tour={collapsed ? "tools" : undefined}
      aria-expanded={!collapsed}
      aria-label={label}
      title={label}
      onClick={onToggle}
      className="relative mx-auto flex size-[46px] shrink-0 items-center justify-center rounded-xl text-ink-secondary hover:bg-raised hover:text-ink"
    >
      <Chevron size={18} aria-hidden="true" />
      {alert && <span data-testid="section-alert" aria-hidden="true" className="absolute end-2 top-2 size-2 rounded-full bg-danger" />}
    </button>
  );
}

export function SidebarFooter({ density, simple = false, owner = null, archived, toolsCollapsed, onToggleTools }: {
  density: SidebarDensity;
  simple?: boolean;
  owner?: string | null;
  archived?: ArchivedBots;
  toolsCollapsed: boolean;
  onToggleTools?: () => void;
}) {
  const dispatch = useStoreDispatch();
  const automationsNeedYou = useAutomationsNeedYou();
  if (QF_PRODUCT_MODE) {
    if (density === "icons") {
      return (
        <div data-sidebar-footer="qf-product" className="flex flex-col items-center px-2 pb-3 pt-2">
          <button
            type="button"
            onClick={() => dispatch({ type: "toggleAppSettings", open: true, section: "ai" })}
            aria-label="工作台设置"
            title="工作台设置"
            className="flex size-9 items-center justify-center rounded-xl text-ink-secondary transition-colors hover:bg-raised hover:text-ink"
          >
            <Settings size={17} aria-hidden="true" />
          </button>
        </div>
      );
    }
    return (
      <div data-sidebar-footer="qf-product" className="border-t border-hairline/40 px-3 pb-3 pt-2.5">
        <div className="flex items-center justify-between gap-2 rounded-xl px-2 py-1.5">
          <div className="flex min-w-0 items-center gap-2">
            <img src="/app-icon.svg" alt="" width={22} height={22} className="size-[22px] shrink-0 rounded-md" />
            <div className="min-w-0">
              <div className="truncate text-[13px] font-medium leading-4 text-ink">{QF_BRAND_NAME}</div>
              <div className="truncate text-[11px] leading-4 text-ink-tertiary">v{QF_VERSION_LABEL}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => dispatch({ type: "toggleAppSettings", open: true, section: "ai" })}
            aria-label="工作台设置"
            title="工作台设置"
            className="flex size-8 shrink-0 items-center justify-center rounded-lg text-ink-secondary transition-colors hover:bg-raised hover:text-ink"
          >
            <Settings size={16} aria-hidden="true" />
          </button>
        </div>
      </div>
    );
  }
  if (simple) return <SimpleSidebarFooter owner={owner} archived={archived} />;
  const icons = density === "icons";
  const toolsOpen = !icons || !toolsCollapsed;
  return (
    <div className={cn("pb-3 pt-2", icons ? "flex flex-col items-center gap-1 px-2" : "mx-2 border-t border-edge")}>
      {icons && <ToolsFoldButton collapsed={toolsCollapsed} alert={toolsCollapsed && automationsNeedYou} onToggle={onToggleTools} />}
      {toolsOpen && <SidebarFooterNav density={density} collapsed={toolsCollapsed} onToggleCollapsed={onToggleTools} />}
      {icons ? (
        <>
          <SidebarPhoneButton density={density} onOpen={() => dispatch(phoneSettingsAction())} />
          <div className="flex flex-col items-center justify-center gap-1">
            <UpdateIndicator />
            <SidebarProfileMenu iconOnly />
          </div>
        </>
      ) : (
        <>
          <CloudRoomCard />
          <CloudUsageCard />
          <StorageNotice className="px-2" />
          <div className="flex items-center gap-1 px-1 not-first:mt-2">
            <div className="min-w-0 flex-1">
              <SidebarProfileMenu />
            </div>
            <SidebarBottomButtons />
          </div>
        </>
      )}
    </div>
  );
}
