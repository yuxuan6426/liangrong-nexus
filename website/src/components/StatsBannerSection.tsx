import { SECTION_INTROS, STATS_ITEMS } from "../data/content";

export function StatsBannerSection() {
  return (
    <section
      id="evidence"
      className="relative overflow-hidden bg-[#07173E] py-[88px] lg:py-[104px]"
    >
      <img
        src="./art/stats-wave-bg.png"
        alt=""
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 size-full object-cover opacity-85"
      />
      <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-[#07173E]/45 via-[#091F54]/35 to-[#07173E]/65" />

      <div className="mx-container relative z-10 px-4 sm:px-6 xl:px-0">
        <div className="mx-auto mb-[52px] max-w-2xl text-center">
          <h2 className="text-[32px] font-semibold leading-[46px] text-white sm:text-[34px]">
            核心实证
          </h2>
          <p className="mt-3 text-[15.5px] leading-[26px] text-white/75">
            {SECTION_INTROS.evidence}
          </p>
        </div>

        <div className="grid grid-cols-1 items-stretch gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {STATS_ITEMS.map((item) => (
            <div
              key={item.label}
              className="flex h-full flex-col items-center justify-center rounded-[12px] border border-white/25 bg-white/[0.06] px-6 py-8 text-center backdrop-blur-sm transition-colors hover:border-white/45 hover:bg-white/[0.1]"
            >
              <div className="text-[34px] font-medium leading-[44px] tracking-tight text-white tabular-nums sm:text-[36px]">
                {item.value}
              </div>
              <div className="mt-2.5 text-[18px] font-medium leading-[26px] text-white/90">
                {item.label}
              </div>
              <div className="mt-1.5 text-[13.5px] leading-[20px] text-white/65">
                {item.detail}
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
