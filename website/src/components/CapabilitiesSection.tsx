import { CheckCircle2, Cloud, Cpu, GitBranch, LayoutGrid, Maximize2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { CAPABILITY_TABS, SECTION_INTROS, type CapabilityTab } from "../data/content";

function TabIcon({ kind, active }: { kind: CapabilityTab["iconKey"]; active: boolean }) {
  const Icon =
    kind === "workbench"
      ? LayoutGrid
      : kind === "tianyan"
        ? Cloud
        : kind === "bridge"
          ? GitBranch
          : Cpu;
  return (
    <Icon
      className={`size-[22px] shrink-0 transition-colors ${
        active ? "text-[#2B5AED]" : "text-[#404040]"
      }`}
      strokeWidth={1.8}
    />
  );
}

export function CapabilitiesSection() {
  const [activeId, setActiveId] = useState(CAPABILITY_TABS[0].id);
  const [zoomOpen, setZoomOpen] = useState(false);

  const active = CAPABILITY_TABS.find((t) => t.id === activeId) ?? CAPABILITY_TABS[0];

  useEffect(() => {
    if (!zoomOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setZoomOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [zoomOpen]);

  return (
    <section
      id="capabilities"
      className="bg-gradient-to-b from-white via-white to-[#F7F9FE]/70 py-[84px] lg:py-[96px]"
    >
      <div className="mx-container px-4 sm:px-6 xl:px-0">
        <div className="mx-auto mb-[52px] max-w-2xl text-center">
          <h2 className="text-[32px] font-semibold leading-[46px] text-[#171717] sm:text-[34px]">
            产品功能
          </h2>
          <p className="mt-3 text-[15.5px] leading-[26px] text-[#595959]">
            {SECTION_INTROS.capabilities}
          </p>
        </div>

        <div className="grid grid-cols-1 items-stretch gap-8 lg:grid-cols-12 lg:gap-10">
          {/* Left vertical accordion aligned to stage height */}
          <div className="flex min-w-0 flex-col justify-between gap-3 lg:col-span-4">
            {CAPABILITY_TABS.map((tab) => {
              const isSelected = tab.id === active.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveId(tab.id)}
                  aria-expanded={isSelected}
                  className={`w-full cursor-pointer rounded-[14px] px-6 py-5 text-left transition-all duration-200 ${
                    isSelected
                      ? "bg-white shadow-[0_12px_32px_-8px_rgba(43,90,237,0.14)] ring-1 ring-[#DCE5FA]"
                      : "bg-[#F7F9FE]/75 hover:bg-[#F1F5FD]"
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <TabIcon kind={tab.iconKey} active={isSelected} />
                    <span
                      className={`text-[18.5px] font-medium leading-[28px] transition-colors ${
                        isSelected ? "text-[#2B5AED]" : "text-[#171717]"
                      }`}
                    >
                      {tab.title}
                    </span>
                  </div>
                  {isSelected && (
                    <div className="mt-3">
                      <p className="text-[14.5px] leading-[25px] text-[#404040]">
                        {tab.description}
                      </p>
                      <div className="mt-3.5 flex flex-wrap gap-2">
                        {tab.highlights.map((chip) => (
                          <span
                            key={chip}
                            className="inline-flex items-center gap-1 rounded-full bg-[#F4F6FD] px-2.5 py-1 text-[12.5px] font-medium text-[#2B5AED]"
                          >
                            <CheckCircle2 className="size-3.5 shrink-0" />
                            {chip}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </button>
              );
            })}
          </div>

          {/* Right locked 3:2 #EBF0FC showcase stage — zero layout shift across all 4 tabs */}
          <div className="flex min-w-0 flex-col rounded-[16px] bg-[#EBF0FC] p-4 sm:p-6 lg:col-span-8">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2.5 sm:flex-nowrap sm:gap-3">
              <div className="flex min-w-0 flex-wrap items-center gap-2 sm:flex-nowrap sm:gap-2.5">
                <span className="shrink-0 rounded-full bg-white px-3 py-1 text-[12.5px] font-medium text-[#2B5AED] shadow-2xs">
                  {active.stageBadge}
                </span>
                <span className="text-[13.5px] leading-snug text-[#404040] sm:text-[14px]">{active.stageCaption}</span>
              </div>
              <button
                type="button"
                onClick={() => setZoomOpen(true)}
                className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-md bg-white/90 px-2.5 py-1 text-[12.5px] font-medium text-[#2B5AED] transition-colors hover:bg-white"
              >
                <Maximize2 className="size-3.5" />
                放大
              </button>
            </div>

            <div
              onClick={() => setZoomOpen(true)}
              className="group relative aspect-[3/2] w-full cursor-zoom-in overflow-hidden rounded-[12px] bg-[#EEF3FF] shadow-[0_14px_34px_-12px_rgba(43,90,237,0.18)] ring-1 ring-white/80"
            >
              <img
                key={active.id}
                src={active.stageImage}
                alt={active.stageAlt}
                className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.015]"
              />
            </div>
          </div>
        </div>
      </div>

      {zoomOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#101216]/72 p-4 backdrop-blur-xs"
          onClick={() => setZoomOpen(false)}
        >
          <div
            className="relative max-h-[92vh] w-full max-w-5xl overflow-auto rounded-[16px] bg-white p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between gap-4">
              <span className="text-[16px] font-medium text-[#171717]">
                {active.title} — {active.stageCaption}
              </span>
              <button
                type="button"
                onClick={() => setZoomOpen(false)}
                aria-label="关闭预览"
                className="flex size-8 cursor-pointer items-center justify-center rounded-lg bg-[#F4F6FD] text-[#171717] hover:bg-[#E5ECFB]"
              >
                <X className="size-4" />
              </button>
            </div>
            <div className="aspect-[3/2] w-full overflow-hidden rounded-xl bg-[#EEF3FF]">
              <img
                src={active.stageImage}
                alt={active.stageAlt}
                className="size-full object-cover"
              />
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
