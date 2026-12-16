import { Settings } from "lucide-react";
import { QF_PRODUCT_MODE } from "@/lib/qf-product";
import { useStore } from "@/state/store";
import { SidebarConnectApps } from "./SidebarConnectApps";
import { SidebarPlaceStatus, useSimplePlace } from "./SidebarFooter";
import { SidebarProfileMenu, useSimpleAccount, type ArchivedBots } from "./SidebarProfileMenu";
import { UpdateIndicator } from "./UpdateIndicator";

export function SidebarRailSeparator() {
  return <div aria-hidden="true" data-sidebar-rail-separator="" className="mx-auto my-1.5 h-px w-8 shrink-0 bg-hairline/70" />;
}

export function SimpleRailFooter({ owner = null, archived }: {
  owner?: string | null;
  archived?: ArchivedBots;
}) {
  const { dispatch } = useStore();
  const place = useSimplePlace();
  const account = useSimpleAccount(place, owner, archived);
  if (QF_PRODUCT_MODE) {
    return (
      <div data-sidebar-rail-footer="qf-product" className="flex flex-col items-center gap-2 px-2 pb-4 pt-2">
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
    <div data-sidebar-rail-footer="" className="relative flex flex-col items-center gap-2 px-2 pb-4 pt-2">
      <SidebarConnectApps circle />
      <UpdateIndicator />
      <SidebarProfileMenu iconOnly rail simple={account} />
      <SidebarPlaceStatus place={place} className="absolute bottom-3 left-full z-40 ml-2 w-56 rounded-md bg-menu px-2 py-1 text-[12px] leading-4 shadow-lg" />
    </div>
  );
}
