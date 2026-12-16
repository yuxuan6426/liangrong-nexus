import { Menu, X } from "lucide-react";
import { useEffect, useState } from "react";
import { DOWNLOAD_CONFIG } from "../config/download";

const NAV_ITEMS = [
  { id: "top", href: "#top", label: "首页" },
  { id: "advantages", href: "#advantages", label: "产品优势" },
  { id: "capabilities", href: "#capabilities", label: "产品功能" },
  { id: "scenarios", href: "#scenarios", label: "应用场景" },
];

export function Navbar() {
  const [active, setActive] = useState("top");
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => {
      const y = window.scrollY + 260;
      const sections = ["scenarios", "capabilities", "advantages"];
      for (const id of sections) {
        const el = document.getElementById(id);
        if (el && y >= el.offsetTop) {
          setActive(id);
          return;
        }
      }
      setActive("top");
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header className="sticky top-0 z-50 h-[60px] border-b border-[#EEF1F7] bg-white/95 backdrop-blur-md">
      <div className="mx-container flex h-full items-center justify-between px-4 sm:px-6 xl:px-0">
        {/* Left: 32px icon + 2-line brand lockup matching mixin.zdxlz.com */}
        <a href="#top" className="flex items-center gap-2.5">
          <img
            src="./brand-logo.png"
            alt="量融智枢"
            className="size-8 rounded-[8px] object-cover shadow-2xs"
          />
          <div className="flex flex-col leading-none">
            <span className="text-[16px] font-semibold tracking-[1px] text-[#171717]">
              {DOWNLOAD_CONFIG.productName}
            </span>
            <span className="mt-0.5 text-[11px] text-[#86909C]">
              {DOWNLOAD_CONFIG.subtitle}
            </span>
          </div>
        </a>

        {/* Center: 4 clean navigation links */}
        <nav className="hidden items-center gap-10 md:flex" aria-label="主导航">
          {NAV_ITEMS.map((item) => {
            const isCurrent = active === item.id;
            return (
              <a
                key={item.id}
                href={item.href}
                onClick={() => setActive(item.id)}
                className={`text-[15px] transition-colors ${
                  isCurrent
                    ? "font-medium text-[#2B5AED]"
                    : "text-[#171717] hover:text-[#2B5AED]"
                }`}
              >
                {item.label}
              </a>
            );
          })}
        </nav>

        {/* Right: crisp solid blue download button scrolling to 3-channel download bar */}
        <div className="hidden items-center md:flex">
          <a
            href="#download"
            className="inline-flex h-[34px] cursor-pointer items-center justify-center rounded-[6px] bg-[#2B5AED] px-5 text-[14px] font-medium tracking-[1px] text-white transition-colors hover:bg-[#1F4CE0]"
          >
            下 载
          </a>
        </div>

        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-label="展开菜单"
          className="inline-flex size-9 cursor-pointer items-center justify-center rounded-md text-[#171717] hover:bg-[#F4F6FD] md:hidden"
        >
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
      </div>

      {open && (
        <div className="border-t border-[#EEF1F7] bg-white px-4 py-3 shadow-md md:hidden">
          <div className="flex flex-col gap-1">
            {NAV_ITEMS.map((item) => (
              <a
                key={item.id}
                href={item.href}
                onClick={() => {
                  setActive(item.id);
                  setOpen(false);
                }}
                className="rounded-lg px-3 py-2.5 text-[15px] text-[#171717] hover:bg-[#F4F6FD]"
              >
                {item.label}
              </a>
            ))}
            <a
              href="#download"
              onClick={() => setOpen(false)}
              className="mt-2 inline-flex h-10 items-center justify-center rounded-[6px] bg-[#2B5AED] text-[14px] font-medium text-white"
            >
              下载客户端
            </a>
          </div>
        </div>
      )}
    </header>
  );
}
