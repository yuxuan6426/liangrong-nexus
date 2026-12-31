import { ADVANTAGES, SECTION_INTROS } from "../data/content";

export function AdvantagesSection() {
  return (
    <section id="advantages" className="bg-white py-[84px] lg:py-[96px]">
      <div className="mx-container px-4 sm:px-6 xl:px-0">
        <div className="mx-auto mb-[52px] max-w-2xl text-center">
          <h2 className="text-[32px] font-semibold leading-[46px] text-[#171717] sm:text-[34px]">
            产品优势
          </h2>
          <p className="mt-3 text-[15.5px] leading-[26px] text-[#595959]">
            {SECTION_INTROS.advantages}
          </p>
        </div>

        <div className="grid grid-cols-1 items-stretch gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {ADVANTAGES.map((item) => (
            <div
              key={item.title}
              className="flex h-full flex-col rounded-[14px] border border-transparent bg-[#F7F9FE] px-6 pb-8 pt-[28px] transition-all duration-200 hover:border-[#5A8AF4] hover:bg-white hover:shadow-[0_14px_34px_-16px_rgba(43,90,237,0.18)]"
            >
              <div className="mx-auto mb-4 flex size-[104px] shrink-0 items-center justify-center">
                <img
                  src={item.icon}
                  alt={item.title}
                  className="size-[100px] object-contain"
                />
              </div>
              <h3 className="mb-3.5 text-center text-[19px] font-medium leading-[28px] text-[#171717]">
                {item.title}
              </h3>
              <p className="flex-1 text-justify text-[15px] leading-[27px] text-[#404040]">
                {item.description}
              </p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
