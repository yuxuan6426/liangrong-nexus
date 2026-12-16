import { ArrowUp, Compass, Download, Layers, Sparkles } from "lucide-react";

export function FloatingDock() {
  const scrollTop = () => window.scrollTo({ top: 0, behavior: "smooth" });

  return (
    <aside
      aria-label="快捷导航"
      className="fixed bottom-8 right-5 z-40 hidden flex-col items-center gap-1 rounded-full bg-white px-2 py-3 shadow-[0_8px_28px_rgba(23,23,23,0.12)] ring-1 ring-[#EEF1F7] xl:flex"
    >
      <button
        type="button"
        onClick={scrollTop}
        className="flex w-12 cursor-pointer flex-col items-center gap-1 rounded-xl py-2 text-[#404040] transition-colors hover:bg-[#F4F6FD] hover:text-[#2B5AED]"
      >
        <ArrowUp className="size-4" />
        <span className="text-[11px]">置顶</span>
      </button>
      <a
        href="#download"
        className="flex w-12 flex-col items-center gap-1 rounded-xl py-2 text-[#404040] transition-colors hover:bg-[#F4F6FD] hover:text-[#2B5AED]"
      >
        <Download className="size-4" />
        <span className="text-[11px]">下载</span>
      </a>
      <a
        href="#advantages"
        className="flex w-12 flex-col items-center gap-1 rounded-xl py-2 text-[#404040] transition-colors hover:bg-[#F4F6FD] hover:text-[#2B5AED]"
      >
        <Sparkles className="size-4" />
        <span className="text-[11px]">优势</span>
      </a>
      <a
        href="#capabilities"
        className="flex w-12 flex-col items-center gap-1 rounded-xl py-2 text-[#404040] transition-colors hover:bg-[#F4F6FD] hover:text-[#2B5AED]"
      >
        <Layers className="size-4" />
        <span className="text-[11px]">功能</span>
      </a>
      <a
        href="#scenarios"
        className="flex w-12 flex-col items-center gap-1 rounded-xl py-2 text-[#404040] transition-colors hover:bg-[#F4F6FD] hover:text-[#2B5AED]"
      >
        <Compass className="size-4" />
        <span className="text-[11px]">场景</span>
      </a>
    </aside>
  );
}
